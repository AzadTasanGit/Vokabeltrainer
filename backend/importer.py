"""Download and import HanDeDict + HSK + radical data into SQLite."""
import re
import json
import sqlite3
import pathlib
import urllib.request
import sys

from .pinyin import convert_pinyin, pinyin_to_flat, strip_diacritics
from .database import get_connection

HANDEDICT_URL = "https://raw.githubusercontent.com/gugray/HanDeDict/master/handedict.u8"

LINE_RE = re.compile(r'^(\S+)\s+(\S+)\s+\[([^\]]+)\]\s+/(.+)/$')

BASE_DIR = pathlib.Path(__file__).parent.parent


def _progress_hook(count, block_size, total_size):
    if total_size > 0:
        pct = min(100, count * block_size * 100 // total_size)
        sys.stdout.write(f"\r  {pct}% ({count * block_size // (1024*1024)} MB)")
        sys.stdout.flush()


def download_handedict(dest_path):
    dest_path = pathlib.Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"  Downloading from {HANDEDICT_URL}")
    urllib.request.urlretrieve(HANDEDICT_URL, str(dest_path), _progress_hook)
    print()  # newline after progress


def parse_line(line):
    line = line.strip()
    if not line or line.startswith('#'):
        return None
    m = LINE_RE.match(line)
    if not m:
        return None
    traditional, simplified, pinyin_raw, defs_raw = m.groups()
    try:
        pinyin_marks = convert_pinyin(pinyin_raw)
    except Exception:
        pinyin_marks = pinyin_raw  # fallback: keep raw
    pinyin_flat = pinyin_to_flat(pinyin_marks)
    definitions = '|'.join(d.strip() for d in defs_raw.split('/') if d.strip())
    return (traditional, simplified, pinyin_raw, pinyin_marks, pinyin_flat, definitions)


def import_handedict(db_path, dict_path):
    conn = get_connection(db_path)
    cur = conn.cursor()

    # Check if already imported
    cur.execute("SELECT COUNT(*) FROM entries")
    if cur.fetchone()[0] > 0:
        print("  Dictionary already imported, skipping.")
        conn.close()
        return

    batch = []
    total = 0

    with open(dict_path, encoding='utf-8', errors='replace') as f:
        for line in f:
            row = parse_line(line)
            if row:
                batch.append(row)
                if len(batch) >= 5000:
                    cur.executemany(
                        "INSERT INTO entries (traditional, simplified, pinyin_numbers, "
                        "pinyin_marks, pinyin_flat, definitions) VALUES (?,?,?,?,?,?)",
                        batch
                    )
                    conn.commit()
                    total += len(batch)
                    sys.stdout.write(f"\r  {total} Einträge importiert...")
                    sys.stdout.flush()
                    batch.clear()

    if batch:
        cur.executemany(
            "INSERT INTO entries (traditional, simplified, pinyin_numbers, "
            "pinyin_marks, pinyin_flat, definitions) VALUES (?,?,?,?,?,?)",
            batch
        )
        conn.commit()
        total += len(batch)

    print(f"\r  {total} Wörterbucheinträge importiert.      ")
    conn.close()


def import_hsk(db_path, hsk_path=None):
    if hsk_path is None:
        hsk_path = BASE_DIR / "data" / "hsk_words.json"

    conn = get_connection(db_path)
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM hsk_words")
    if cur.fetchone()[0] > 0:
        conn.close()
        return

    with open(hsk_path, encoding='utf-8') as f:
        words = json.load(f)

    rows = [(w['simplified'], w['pinyin_marks'], w['meaning_de'], w['hsk_level'])
            for w in words]
    cur.executemany(
        "INSERT OR IGNORE INTO hsk_words (simplified, pinyin_marks, meaning_de, hsk_level) "
        "VALUES (?,?,?,?)",
        rows
    )
    conn.commit()
    print(f"  {len(rows)} HSK-Vokabeln importiert.")
    conn.close()


def import_radicals(db_path, radicals_path=None):
    if radicals_path is None:
        radicals_path = BASE_DIR / "data" / "radicals.json"

    conn = get_connection(db_path)
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM radicals")
    if cur.fetchone()[0] > 0:
        conn.close()
        return

    with open(radicals_path, encoding='utf-8') as f:
        radicals = json.load(f)

    # Deduplicate by character (radicals.json may have duplicates for sort_order reasons)
    seen = set()
    rows = []
    for r in radicals:
        if r['character'] not in seen:
            seen.add(r['character'])
            rows.append((
                r['character'],
                r['kangxi_number'],
                r['stroke_count'],
                r['pinyin_marks'],
                r['meaning_de'],
                r.get('meaning_en', r['meaning_de']),
                json.dumps(r['example_chars'], ensure_ascii=False),
                r['sort_order']
            ))

    cur.executemany(
        "INSERT OR IGNORE INTO radicals "
        "(character, kangxi_number, stroke_count, pinyin_marks, meaning_de, meaning_en, "
        "example_chars, sort_order) VALUES (?,?,?,?,?,?,?,?)",
        rows
    )
    conn.commit()

    # Initialize progress rows for all radicals
    cur.execute("SELECT id FROM radicals")
    radical_ids = [r[0] for r in cur.fetchall()]
    cur.executemany(
        "INSERT OR IGNORE INTO radical_progress (radical_id, status) VALUES (?, 'unseen')",
        [(rid,) for rid in radical_ids]
    )
    conn.commit()
    print(f"  {len(rows)} Radikale importiert.")
    conn.close()
