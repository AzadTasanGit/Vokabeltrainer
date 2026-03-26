import json
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import backend.database as db_module

router = APIRouter()


class ProgressRequest(BaseModel):
    status: str  # unseen, learning, known


@router.get("/")
def list_radicals():
    conn = db_module.get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT r.*, rp.status, rp.last_seen
        FROM radicals r
        LEFT JOIN radical_progress rp ON r.id = rp.radical_id
        ORDER BY r.sort_order
    """)
    radicals = []
    for row in cur.fetchall():
        d = dict(row)
        d['example_chars'] = json.loads(d['example_chars'])
        d['status'] = d['status'] or 'unseen'
        radicals.append(d)
    conn.close()
    return {"radicals": radicals}


@router.get("/stats")
def radical_stats():
    conn = db_module.get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT rp.status, COUNT(*) as cnt
        FROM radical_progress rp
        GROUP BY rp.status
    """)
    stats = {r['status']: r['cnt'] for r in cur.fetchall()}
    cur.execute("SELECT COUNT(*) FROM radicals")
    total = cur.fetchone()[0]
    conn.close()
    return {
        "total": total,
        "known": stats.get('known', 0),
        "learning": stats.get('learning', 0),
        "unseen": stats.get('unseen', total)
    }


@router.get("/{radical_id}")
def get_radical(radical_id: int):
    conn = db_module.get_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT r.*, rp.status, rp.last_seen
        FROM radicals r
        LEFT JOIN radical_progress rp ON r.id = rp.radical_id
        WHERE r.id = ?
    """, (radical_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Radikal nicht gefunden")

    d = dict(row)
    d['example_chars'] = json.loads(d['example_chars'])
    d['status'] = d['status'] or 'unseen'

    # Find user vocab words containing this radical or its variants
    radical_char = d['character']
    # Also check simplified variants field
    cur.execute("""
        SELECT e.id, e.simplified, e.traditional, e.pinyin_marks, e.definitions
        FROM user_vocab uv
        JOIN entries e ON uv.entry_id = e.id
        WHERE e.simplified LIKE ? OR e.traditional LIKE ?
        LIMIT 20
    """, (f'%{radical_char}%', f'%{radical_char}%'))

    vocab_words = []
    for r in cur.fetchall():
        wd = dict(r)
        wd['definitions_list'] = wd['definitions'].split('|')[:2] if wd['definitions'] else []
        vocab_words.append(wd)

    d['vocab_words'] = vocab_words

    # Find HSK words containing this radical
    cur.execute("""
        SELECT simplified, pinyin_marks, meaning_de, hsk_level
        FROM hsk_words
        WHERE simplified LIKE ?
        ORDER BY hsk_level, simplified
        LIMIT 15
    """, (f'%{radical_char}%',))
    d['hsk_words'] = [dict(r) for r in cur.fetchall()]

    conn.close()
    return d


@router.post("/{radical_id}/progress")
def update_progress(radical_id: int, req: ProgressRequest):
    if req.status not in ('unseen', 'learning', 'known'):
        raise HTTPException(status_code=422, detail="Status muss 'unseen', 'learning' oder 'known' sein")

    conn = db_module.get_connection()
    cur = conn.cursor()

    cur.execute("SELECT id FROM radicals WHERE id = ?", (radical_id,))
    if not cur.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Radikal nicht gefunden")

    cur.execute("""
        INSERT INTO radical_progress (radical_id, status, last_seen)
        VALUES (?, ?, datetime('now'))
        ON CONFLICT(radical_id) DO UPDATE SET
            status = excluded.status,
            last_seen = excluded.last_seen
    """, (radical_id, req.status))
    conn.commit()
    conn.close()
    return {"message": "Fortschritt aktualisiert", "status": req.status}
