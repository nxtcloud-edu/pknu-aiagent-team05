import os
import sqlite3
import time

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
DB_PATH = os.environ.get("DB_PATH", os.path.join(DATA_DIR, "debate.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS threads (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  a_label TEXT NOT NULL,
  b_label TEXT NOT NULL,
  first_side TEXT NOT NULL CHECK (first_side IN ('A','B')),
  status TEXT NOT NULL DEFAULT 'ready' CHECK (status IN ('ready','hidden')),
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS debates (
  thread_id INTEGER NOT NULL REFERENCES threads(id),
  seq INTEGER NOT NULL,
  side TEXT NOT NULL CHECK (side IN ('A','B')),
  kind TEXT NOT NULL,            -- claim | rebuttal
  content TEXT NOT NULL,
  source TEXT,                   -- 출처 URL (없으면 의견)
  is_fact INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (thread_id, seq)
);
CREATE TABLE IF NOT EXISTS votes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  thread_id INTEGER NOT NULL REFERENCES threads(id),
  anon_id TEXT NOT NULL,
  first_choice TEXT CHECK (first_choice IN ('A','B')),
  final_choice TEXT CHECK (final_choice IN ('A','B')),
  influence_seq INTEGER,         -- 마음을 움직인 발언 (없음 = NULL)
  age_group TEXT,
  gender TEXT,
  status TEXT NOT NULL CHECK (status IN ('first','done','skipped')),
  ip_hash TEXT,                  -- 7일 후 비움
  excluded INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  UNIQUE (thread_id, anon_id)
);
CREATE INDEX IF NOT EXISTS idx_votes_ip ON votes(thread_id, ip_hash, created_at);
"""


def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init():
    with connect() as con:
        con.executescript(SCHEMA)


def purge_ip_hashes(days=7):
    with connect() as con:
        con.execute("UPDATE votes SET ip_hash=NULL WHERE ip_hash IS NOT NULL AND created_at < ?",
                    (int(time.time()) - days * 86400,))
