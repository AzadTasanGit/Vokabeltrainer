import re as _re
from fastapi import APIRouter, Query, HTTPException
import backend.database as db_module

router = APIRouter()

_RANK_COLS = """
    COALESCE(h.hsk_level, 99)  AS hsk_rank,
    LENGTH(e.simplified)        AS char_len
"""
_RANK_ORDER = "hsk_rank ASC, char_len ASC"

_BASE_SELECT = """
    SELECT e.*,
           uv.id    AS vocab_id,
           uv.notes AS vocab_notes,
           {rank_cols}
    FROM entries e
    LEFT JOIN user_vocab  uv ON e.id        = uv.entry_id
    LEFT JOIN hsk_words   h  ON e.simplified = h.simplified
""".format(rank_cols=_RANK_COLS)

# Matches a single "pure pinyin" query (no tones, lowercase letters only)
_PINYIN_RE = _re.compile(r'^[a-z]{1,8}$')


def _row_to_dict(row):
    d = dict(row)
    d['definitions_list'] = d['definitions'].split('|') if d.get('definitions') else []
    return d


def _detect_query_type(q: str) -> str:
    if any('\u4e00' <= c <= '\u9fff' for c in q):
        return 'chinese'
    if any(c in 'āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ' for c in q):
        return 'pinyin_marks'
    return 'latin'


def _escape_fts(q: str) -> str:
    return q.replace('"', '""')


def _not_in(seen_ids):
    return ','.join('?' * len(seen_ids)) if seen_ids else '0'


def _def_tier(definitions: str, word: str) -> int:
    """
    0 = word found in main definition (before first Bsp.)
    1 = word found only in example sentences
    2 = not found in definitions at all (matched elsewhere)
    """
    try:
        pat = _re.compile(r'\b' + _re.escape(word) + r'\b', _re.IGNORECASE)
        for defn in definitions.split('|'):
            main = defn.split('Bsp.')[0]
            if pat.search(main):
                return 0
            if pat.search(defn):
                return 1
    except Exception:
        pass
    return 2


@router.get("/search")
def search(
    q: str = Query(..., min_length=1),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    in_vocab: bool = Query(False),
):
    q = q.strip()
    qtype = _detect_query_type(q)
    conn = db_module.get_connection()
    cur = conn.cursor()
    results = []
    seen_ids: set[int] = set()

    try:
        if qtype == 'chinese':
            # Exact match
            cur.execute(
                _BASE_SELECT +
                "WHERE e.simplified = ? OR e.traditional = ? "
                f"ORDER BY {_RANK_ORDER} LIMIT ?",
                (q, q, limit)
            )
            for row in cur.fetchall():
                d = _row_to_dict(row); seen_ids.add(d['id']); results.append(d)

            # Partial LIKE
            if len(results) < limit:
                cur.execute(
                    _BASE_SELECT +
                    f"WHERE (e.simplified LIKE ? OR e.traditional LIKE ?) "
                    f"AND e.id NOT IN ({_not_in(seen_ids)}) "
                    f"ORDER BY {_RANK_ORDER} LIMIT ?",
                    [f'%{q}%', f'%{q}%', *seen_ids, limit - len(results)]
                )
                for row in cur.fetchall():
                    d = _row_to_dict(row)
                    if d['id'] not in seen_ids:
                        seen_ids.add(d['id']); results.append(d)

        elif qtype == 'pinyin_marks':
            q_lower = q.lower()
            escaped = _escape_fts(q_lower)
            try:
                cur.execute(
                    _BASE_SELECT +
                    "JOIN entries_fts ON e.id = entries_fts.rowid "
                    f"WHERE entries_fts MATCH ? ORDER BY {_RANK_ORDER} LIMIT ? OFFSET ?",
                    [f'pinyin_marks:{escaped}', limit, offset]
                )
                results = [_row_to_dict(r) for r in cur.fetchall()]
                seen_ids = {r['id'] for r in results}
            except Exception:
                pass

            # Fallback: flat pinyin prefix
            if len(results) < limit:
                import unicodedata
                flat = ''.join(
                    c for c in unicodedata.normalize('NFD', q_lower)
                    if unicodedata.category(c) != 'Mn'
                ).replace('ü', 'u')
                cur.execute(
                    _BASE_SELECT +
                    f"WHERE e.pinyin_flat LIKE ? AND e.id NOT IN ({_not_in(seen_ids)}) "
                    f"ORDER BY {_RANK_ORDER} LIMIT ?",
                    [f'{flat}%', *seen_ids, limit - len(results)]
                )
                for row in cur.fetchall():
                    d = _row_to_dict(row)
                    if d['id'] not in seen_ids:
                        seen_ids.add(d['id']); results.append(d)

        else:  # latin: German keyword OR flat pinyin
            q_lower = q.lower()
            escaped = _escape_fts(q_lower)

            # ── Tier A: exact flat-pinyin match (e.g. "xue" → 学, "wo" → 我) ──
            if _PINYIN_RE.match(q_lower):
                cur.execute(
                    _BASE_SELECT +
                    f"WHERE e.pinyin_flat = ? ORDER BY {_RANK_ORDER} LIMIT ?",
                    [q_lower, min(5, limit)]
                )
                for row in cur.fetchall():
                    d = _row_to_dict(row)
                    d['_tier'] = 0
                    if d['id'] not in seen_ids:
                        seen_ids.add(d['id']); results.append(d)

            # ── Tier B+C: FTS on all columns (definitions + pinyin_flat) ──
            try:
                cur.execute(
                    _BASE_SELECT +
                    "JOIN entries_fts ON e.id = entries_fts.rowid "
                    f"WHERE entries_fts MATCH ? AND e.id NOT IN ({_not_in(seen_ids)}) "
                    f"ORDER BY {_RANK_ORDER} LIMIT ? OFFSET ?",
                    [f'"{escaped}"', *seen_ids, limit, offset]
                )
                for row in cur.fetchall():
                    d = _row_to_dict(row)
                    if d['id'] not in seen_ids:
                        seen_ids.add(d['id']); results.append(d)
            except Exception:
                pass

            # Broader unquoted FTS if still few results
            if len(results) < limit // 2:
                try:
                    cur.execute(
                        _BASE_SELECT +
                        "JOIN entries_fts ON e.id = entries_fts.rowid "
                        f"WHERE entries_fts MATCH ? AND e.id NOT IN ({_not_in(seen_ids)}) "
                        f"ORDER BY {_RANK_ORDER} LIMIT ?",
                        [escaped, *seen_ids, limit - len(results)]
                    )
                    for row in cur.fetchall():
                        d = _row_to_dict(row)
                        if d['id'] not in seen_ids:
                            seen_ids.add(d['id']); results.append(d)
                except Exception:
                    pass

            # Flat-pinyin prefix fallback
            if _PINYIN_RE.match(q_lower) and len(results) < limit:
                cur.execute(
                    _BASE_SELECT +
                    f"WHERE e.pinyin_flat LIKE ? AND e.id NOT IN ({_not_in(seen_ids)}) "
                    f"ORDER BY {_RANK_ORDER} LIMIT ?",
                    [f'{q_lower}%', *seen_ids, limit - len(results)]
                )
                for row in cur.fetchall():
                    d = _row_to_dict(row)
                    if d['id'] not in seen_ids:
                        seen_ids.add(d['id']); results.append(d)

            # ── Re-rank: separate main-definition hits from example-sentence hits ──
            # Tier A results (exact pinyin) keep _tier=0; others get scored by def match.
            for r in results:
                if '_tier' not in r:
                    r['_tier'] = 1 + _def_tier(r.get('definitions', ''), q_lower)
            results.sort(key=lambda r: (r['_tier'], r.get('hsk_rank', 99), r.get('char_len', 99)))

    finally:
        conn.close()

    if in_vocab:
        results = [r for r in results if r.get('vocab_id')]

    # Annotate each result with whether it's a "primary" hit for the divider in the UI
    for r in results:
        r['is_secondary'] = r.get('_tier', 0) >= 2  # example-only or non-def match

    return {"results": results, "query": q, "type": qtype}


@router.get("/entry/{entry_id}")
def get_entry(entry_id: int):
    conn = db_module.get_connection()
    cur = conn.cursor()
    cur.execute(_BASE_SELECT + "WHERE e.id = ?", (entry_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")
    return _row_to_dict(row)


@router.get("/lookup")
def lookup(char: str = Query(..., min_length=1)):
    conn = db_module.get_connection()
    cur = conn.cursor()
    cur.execute(
        _BASE_SELECT +
        f"WHERE e.simplified = ? OR e.traditional = ? ORDER BY {_RANK_ORDER} LIMIT 5",
        (char, char)
    )
    results = [_row_to_dict(r) for r in cur.fetchall()]
    conn.close()
    return {"results": results}
