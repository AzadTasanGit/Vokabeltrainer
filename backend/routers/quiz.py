from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from datetime import date
import backend.database as db_module
from backend.srs import apply_sm2

router = APIRouter()


class ReviewRequest(BaseModel):
    card_id: int
    quality: int  # 0=Again, 2=Hard, 4=Good, 5=Easy


@router.get("/due")
def get_due_cards(
    limit: int = Query(20, ge=1, le=100),
    direction: Optional[str] = Query(None, description="de_zh, zh_de, or None for both")
):
    conn = db_module.get_connection()
    cur = conn.cursor()

    today = date.today().isoformat()

    direction_filter = ""
    params = [today]
    if direction in ('de_zh', 'zh_de'):
        direction_filter = "AND sc.direction = ?"
        params.append(direction)

    params.append(limit)

    cur.execute(f"""
        SELECT sc.id, sc.vocab_id, sc.direction, sc.repetitions,
               sc.ease_factor, sc.interval_days, sc.due_date, sc.last_reviewed,
               e.simplified, e.traditional, e.pinyin_marks, e.definitions,
               uv.notes
        FROM srs_cards sc
        JOIN user_vocab uv ON sc.vocab_id = uv.id
        JOIN entries e ON uv.entry_id = e.id
        WHERE sc.due_date <= ?
        {direction_filter}
        ORDER BY sc.due_date ASC, sc.ease_factor ASC
        LIMIT ?
    """, params)

    cards = []
    for r in cur.fetchall():
        d = dict(r)
        d['definitions_list'] = d['definitions'].split('|') if d['definitions'] else []
        cards.append(d)

    conn.close()
    return {"cards": cards, "total": len(cards)}


@router.get("/stats")
def get_stats():
    conn = db_module.get_connection()
    cur = conn.cursor()
    today = date.today().isoformat()

    cur.execute("SELECT COUNT(*) FROM srs_cards WHERE due_date <= ?", (today,))
    due_today = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM user_vocab")
    total_words = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM srs_cards")
    total_cards = cur.fetchone()[0]

    cur.execute("""
        SELECT COUNT(*) FROM srs_cards
        WHERE repetitions = 0 AND due_date <= ?
    """, (today,))
    new_cards = cur.fetchone()[0]

    # Reviews in last 7 days
    cur.execute("""
        SELECT date(reviewed_at) as day, COUNT(*) as cnt
        FROM review_log
        WHERE reviewed_at >= date('now', '-6 days')
        GROUP BY day
        ORDER BY day
    """)
    daily_reviews = [{"date": r[0], "count": r[1]} for r in cur.fetchall()]

    # Total reviews all time
    cur.execute("SELECT COUNT(*) FROM review_log")
    total_reviews = cur.fetchone()[0]

    # Streak: consecutive days with at least one review
    cur.execute("""
        SELECT DISTINCT date(reviewed_at) as day
        FROM review_log
        ORDER BY day DESC
    """)
    days = [r[0] for r in cur.fetchall()]
    streak = 0
    check_date = date.today()
    for d in days:
        if d == check_date.isoformat():
            streak += 1
            from datetime import timedelta
            check_date -= timedelta(days=1)
        else:
            break

    conn.close()
    return {
        "due_today": due_today,
        "new_cards": new_cards,
        "total_words": total_words,
        "total_cards": total_cards,
        "total_reviews": total_reviews,
        "streak_days": streak,
        "daily_reviews": daily_reviews
    }


@router.post("/review")
def submit_review(req: ReviewRequest):
    if req.quality not in (0, 2, 4, 5):
        raise HTTPException(status_code=422, detail="quality muss 0, 2, 4 oder 5 sein")

    conn = db_module.get_connection()
    cur = conn.cursor()

    cur.execute(
        "SELECT id, repetitions, ease_factor, interval_days, due_date "
        "FROM srs_cards WHERE id = ?",
        (req.card_id,)
    )
    card = cur.fetchone()
    if not card:
        conn.close()
        raise HTTPException(status_code=404, detail="Karte nicht gefunden")

    new_reps, new_ef, new_interval, new_due = apply_sm2(
        card['repetitions'], card['ease_factor'],
        card['interval_days'], req.quality
    )

    cur.execute("""
        UPDATE srs_cards
        SET repetitions = ?, ease_factor = ?, interval_days = ?,
            due_date = ?, last_reviewed = datetime('now')
        WHERE id = ?
    """, (new_reps, new_ef, new_interval, new_due, req.card_id))

    cur.execute("""
        INSERT INTO review_log (card_id, quality, interval_after, ease_after)
        VALUES (?, ?, ?, ?)
    """, (req.card_id, req.quality, new_interval, new_ef))

    conn.commit()
    conn.close()

    return {
        "card_id": req.card_id,
        "repetitions": new_reps,
        "ease_factor": round(new_ef, 2),
        "interval_days": new_interval,
        "due_date": new_due
    }


@router.get("/card/{card_id}")
def get_card(card_id: int):
    conn = db_module.get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT sc.*, e.simplified, e.traditional, e.pinyin_marks, e.definitions, uv.notes
        FROM srs_cards sc
        JOIN user_vocab uv ON sc.vocab_id = uv.id
        JOIN entries e ON uv.entry_id = e.id
        WHERE sc.id = ?
    """, (card_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Karte nicht gefunden")
    d = dict(row)
    d['definitions_list'] = d['definitions'].split('|') if d['definitions'] else []
    return d
