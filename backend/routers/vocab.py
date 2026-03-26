from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from datetime import date
import backend.database as db_module

router = APIRouter()


class AddVocabRequest(BaseModel):
    entry_id: int


class UpdateVocabRequest(BaseModel):
    notes: Optional[str] = None


def _srs_status(repetitions, ease_factor, interval_days, due_date):
    today = date.today().isoformat()
    if repetitions == 0 and interval_days == 1 and due_date <= today:
        return "new"
    if due_date <= today:
        return "due"
    if interval_days >= 21:
        return "mastered"
    return "learning"


@router.get("/")
def list_vocab(sort: str = "added_at"):
    conn = db_module.get_connection()
    cur = conn.cursor()

    valid_sorts = {"added_at", "simplified", "due_date"}
    if sort not in valid_sorts:
        sort = "added_at"

    sort_col = {
        "added_at": "uv.added_at DESC",
        "simplified": "e.simplified ASC",
        "due_date": "MIN(sc.due_date) ASC"
    }[sort]

    cur.execute(f"""
        SELECT uv.id, uv.entry_id, uv.added_at, uv.notes,
               e.simplified, e.traditional, e.pinyin_marks, e.definitions,
               MIN(sc.due_date) as next_due,
               MIN(sc.ease_factor) as min_ease,
               MIN(sc.interval_days) as min_interval,
               MIN(sc.repetitions) as min_reps
        FROM user_vocab uv
        JOIN entries e ON uv.entry_id = e.id
        LEFT JOIN srs_cards sc ON sc.vocab_id = uv.id
        GROUP BY uv.id
        ORDER BY {sort_col}
    """)

    rows = []
    for r in cur.fetchall():
        d = dict(r)
        d['definitions_list'] = d['definitions'].split('|') if d['definitions'] else []
        d['srs_status'] = _srs_status(
            d['min_reps'] or 0,
            d['min_ease'] or 2.5,
            d['min_interval'] or 1,
            d['next_due'] or date.today().isoformat()
        )
        rows.append(d)

    conn.close()
    return {"vocab": rows, "total": len(rows)}


@router.post("/", status_code=201)
def add_vocab(req: AddVocabRequest):
    conn = db_module.get_connection()
    cur = conn.cursor()

    # Check entry exists
    cur.execute("SELECT id FROM entries WHERE id = ?", (req.entry_id,))
    if not cur.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Wörterbucheintrag nicht gefunden")

    # Check not already in vocab
    cur.execute("SELECT id FROM user_vocab WHERE entry_id = ?", (req.entry_id,))
    existing = cur.fetchone()
    if existing:
        conn.close()
        return {"vocab_id": existing[0], "message": "Bereits in deinen Vokabeln"}

    try:
        cur.execute(
            "INSERT INTO user_vocab (entry_id) VALUES (?)",
            (req.entry_id,)
        )
        vocab_id = cur.lastrowid

        # Create two SRS cards
        cur.execute(
            "INSERT INTO srs_cards (vocab_id, direction) VALUES (?, 'de_zh')",
            (vocab_id,)
        )
        cur.execute(
            "INSERT INTO srs_cards (vocab_id, direction) VALUES (?, 'zh_de')",
            (vocab_id,)
        )
        conn.commit()
    except Exception as e:
        conn.rollback()
        conn.close()
        raise HTTPException(status_code=500, detail=str(e))

    conn.close()
    return {"vocab_id": vocab_id, "message": "Vokabel hinzugefügt"}


@router.delete("/{vocab_id}", status_code=200)
def delete_vocab(vocab_id: int):
    conn = db_module.get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM user_vocab WHERE id = ?", (vocab_id,))
    if not cur.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Vokabel nicht gefunden")
    cur.execute("DELETE FROM user_vocab WHERE id = ?", (vocab_id,))
    conn.commit()
    conn.close()
    return {"message": "Vokabel gelöscht"}


@router.patch("/{vocab_id}")
def update_vocab(vocab_id: int, req: UpdateVocabRequest):
    conn = db_module.get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM user_vocab WHERE id = ?", (vocab_id,))
    if not cur.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Vokabel nicht gefunden")
    cur.execute("UPDATE user_vocab SET notes = ? WHERE id = ?", (req.notes, vocab_id))
    conn.commit()
    conn.close()
    return {"message": "Notizen aktualisiert"}
