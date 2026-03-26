import sqlite3
import pathlib

DB_PATH = pathlib.Path(__file__).parent.parent / "data" / "vokabel.db"


def get_connection(db_path=None):
    path = str(db_path or DB_PATH)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA cache_size = -65536")
    return conn


def create_schema(db_path=None):
    conn = get_connection(db_path)
    cur = conn.cursor()

    cur.executescript("""
        CREATE TABLE IF NOT EXISTS entries (
            id              INTEGER PRIMARY KEY,
            traditional     TEXT NOT NULL,
            simplified      TEXT NOT NULL,
            pinyin_numbers  TEXT NOT NULL,
            pinyin_marks    TEXT NOT NULL,
            pinyin_flat     TEXT NOT NULL,
            definitions     TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_entries_simplified ON entries(simplified);
        CREATE INDEX IF NOT EXISTS idx_entries_traditional ON entries(traditional);

        CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(
            simplified,
            traditional,
            pinyin_marks,
            pinyin_flat,
            definitions,
            content='entries',
            content_rowid='id',
            tokenize='unicode61'
        );

        CREATE TRIGGER IF NOT EXISTS entries_ai AFTER INSERT ON entries BEGIN
            INSERT INTO entries_fts(rowid, simplified, traditional, pinyin_marks, pinyin_flat, definitions)
            VALUES (new.id, new.simplified, new.traditional, new.pinyin_marks, new.pinyin_flat, new.definitions);
        END;

        CREATE TRIGGER IF NOT EXISTS entries_ad AFTER DELETE ON entries BEGIN
            INSERT INTO entries_fts(entries_fts, rowid, simplified, traditional, pinyin_marks, pinyin_flat, definitions)
            VALUES ('delete', old.id, old.simplified, old.traditional, old.pinyin_marks, old.pinyin_flat, old.definitions);
        END;

        CREATE TRIGGER IF NOT EXISTS entries_au AFTER UPDATE ON entries BEGIN
            INSERT INTO entries_fts(entries_fts, rowid, simplified, traditional, pinyin_marks, pinyin_flat, definitions)
            VALUES ('delete', old.id, old.simplified, old.traditional, old.pinyin_marks, old.pinyin_flat, old.definitions);
            INSERT INTO entries_fts(rowid, simplified, traditional, pinyin_marks, pinyin_flat, definitions)
            VALUES (new.id, new.simplified, new.traditional, new.pinyin_marks, new.pinyin_flat, new.definitions);
        END;

        CREATE TABLE IF NOT EXISTS user_vocab (
            id       INTEGER PRIMARY KEY,
            entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE UNIQUE,
            added_at TEXT NOT NULL DEFAULT (datetime('now')),
            notes    TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_user_vocab_entry ON user_vocab(entry_id);

        CREATE TABLE IF NOT EXISTS srs_cards (
            id            INTEGER PRIMARY KEY,
            vocab_id      INTEGER NOT NULL REFERENCES user_vocab(id) ON DELETE CASCADE,
            direction     TEXT NOT NULL CHECK(direction IN ('de_zh', 'zh_de')),
            repetitions   INTEGER NOT NULL DEFAULT 0,
            ease_factor   REAL    NOT NULL DEFAULT 2.5,
            interval_days INTEGER NOT NULL DEFAULT 1,
            due_date      TEXT    NOT NULL DEFAULT (date('now')),
            last_reviewed TEXT,
            UNIQUE(vocab_id, direction)
        );

        CREATE INDEX IF NOT EXISTS idx_srs_due ON srs_cards(due_date);
        CREATE INDEX IF NOT EXISTS idx_srs_vocab ON srs_cards(vocab_id);

        CREATE TABLE IF NOT EXISTS review_log (
            id             INTEGER PRIMARY KEY,
            card_id        INTEGER NOT NULL REFERENCES srs_cards(id) ON DELETE CASCADE,
            reviewed_at    TEXT    NOT NULL DEFAULT (datetime('now')),
            quality        INTEGER NOT NULL CHECK(quality BETWEEN 0 AND 5),
            interval_after INTEGER NOT NULL,
            ease_after     REAL    NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_review_log_card ON review_log(card_id);
        CREATE INDEX IF NOT EXISTS idx_review_log_date ON review_log(reviewed_at);

        CREATE TABLE IF NOT EXISTS hsk_words (
            id           INTEGER PRIMARY KEY,
            simplified   TEXT NOT NULL UNIQUE,
            pinyin_marks TEXT NOT NULL,
            meaning_de   TEXT NOT NULL,
            hsk_level    INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_hsk_level ON hsk_words(hsk_level);

        CREATE TABLE IF NOT EXISTS radicals (
            id             INTEGER PRIMARY KEY,
            character      TEXT NOT NULL UNIQUE,
            kangxi_number  INTEGER NOT NULL,
            stroke_count   INTEGER NOT NULL,
            pinyin_marks   TEXT NOT NULL,
            meaning_de     TEXT NOT NULL,
            meaning_en     TEXT NOT NULL,
            example_chars  TEXT NOT NULL,
            sort_order     INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS radical_progress (
            id         INTEGER PRIMARY KEY,
            radical_id INTEGER NOT NULL REFERENCES radicals(id) ON DELETE CASCADE UNIQUE,
            status     TEXT NOT NULL DEFAULT 'unseen'
                           CHECK(status IN ('unseen', 'learning', 'known')),
            last_seen  TEXT
        );
    """)

    conn.commit()
    conn.close()
