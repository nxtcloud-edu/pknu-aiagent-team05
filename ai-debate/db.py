import json
import os
import sqlite3
import time

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE, "data")
DB_PATH = os.environ.get("DB_PATH", os.path.join(DATA_DIR, "debate.db"))
SEED_PATH = os.environ.get("SEED_PATH", os.path.join(BASE, "seed", "threads.json"))
SCHEMA_VERSION = 2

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
  kind TEXT NOT NULL CHECK (kind IN ('claim','rebuttal','attack')),
  content TEXT NOT NULL,
  source TEXT,                   -- 출처 URL (없으면 의견)
  is_fact INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (thread_id, seq)
);
CREATE TABLE IF NOT EXISTS votes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  thread_id INTEGER NOT NULL REFERENCES threads(id),
  first_choice TEXT NOT NULL CHECK (first_choice IN ('A','B')),
  final_choice TEXT CHECK (final_choice IN ('A','B')),
  influence_seq INTEGER,         -- 마음을 움직인 발언 (없음 = NULL)
  age_group TEXT,
  gender TEXT,
  status TEXT NOT NULL CHECK (status IN ('first','done')),
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_votes_thread ON votes(thread_id, status);
"""


def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init():
    """스키마 생성. 이전 버전(ver1) DB는 개발용이므로 초기화한다."""
    con = connect()
    try:
        ver = con.execute("PRAGMA user_version").fetchone()[0]
        if ver < SCHEMA_VERSION:
            for t in ("votes", "debates", "threads"):
                con.execute(f"DROP TABLE IF EXISTS {t}")
        con.executescript(SCHEMA)
        con.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        con.commit()
    finally:
        con.close()


def insert_thread(con, title, a_label, b_label, first_side, debates, created_at=None):
    """debates: [{seq, side, kind, content, source, is_fact}] 를 한 번에 저장한다."""
    cur = con.execute("INSERT INTO threads (title, a_label, b_label, first_side, status, created_at) "
                      "VALUES (?,?,?,?,'ready',?)", (title, a_label, b_label, first_side, created_at or int(time.time())))
    tid = cur.lastrowid
    for d in debates:
        con.execute("INSERT INTO debates (thread_id, seq, side, kind, content, source, is_fact) VALUES (?,?,?,?,?,?,?)",
                    (tid, d["seq"], d["side"], d["kind"], d["content"], d.get("source"), int(bool(d.get("is_fact")))))
    return tid


def load_seed():
    """스레드가 하나도 없으면 seed/threads.json의 샘플 스레드를 등록한다. 등록한 개수를 반환."""
    if not os.path.exists(SEED_PATH):
        return 0
    with connect() as con:
        if con.execute("SELECT COUNT(*) FROM threads").fetchone()[0]:
            return 0
        with open(SEED_PATH, encoding="utf-8") as f:
            items = json.load(f)
        for t in items:
            insert_thread(con, t["title"], t["a_label"], t["b_label"], t["first_side"], t["debates"])
        return len(items)
