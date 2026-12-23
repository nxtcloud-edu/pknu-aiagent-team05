import json
import os
import random
import sqlite3
import time

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE, "data")
DB_PATH = os.environ.get("DB_PATH", os.path.join(DATA_DIR, "debate.db"))
SEED_PATH = os.environ.get("SEED_PATH", os.path.join(BASE, "seed", "posts.json"))
SCHEMA_VERSION = 4

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  head TEXT NOT NULL DEFAULT '일반',
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  author_ip TEXT NOT NULL,
  op_stance TEXT NOT NULL,
  counter_stance TEXT NOT NULL,
  third_stance TEXT NOT NULL,
  views INTEGER NOT NULL DEFAULT 0,
  up INTEGER NOT NULL DEFAULT 0,
  down INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'ready' CHECK (status IN ('ready','hidden')),
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS personas (
  post_id INTEGER NOT NULL REFERENCES posts(id),
  num INTEGER NOT NULL,              -- 1~3
  ip TEXT NOT NULL,                  -- 화면에 보이는 가짜 IP 앞자리
  trait TEXT NOT NULL,               -- 숨겨진 성향 id
  stance TEXT NOT NULL,              -- 입장
  PRIMARY KEY (post_id, num)
);
CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id INTEGER NOT NULL REFERENCES posts(id),
  parent_id INTEGER REFERENCES comments(id),   -- 답글 대상 (없으면 NULL)
  author TEXT NOT NULL CHECK (author IN ('ai','user')),
  num INTEGER,                                  -- AI 유동 번호
  ip TEXT NOT NULL,
  content TEXT NOT NULL,
  up INTEGER NOT NULL DEFAULT 0,
  down INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(post_id, id);
"""


def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init():
    """스키마 생성. 이전 버전 DB는 개발용이므로 초기화한다."""
    con = connect()
    try:
        ver = con.execute("PRAGMA user_version").fetchone()[0]
        if ver < SCHEMA_VERSION:
            for t in ("comments", "personas", "posts", "matches", "votes", "debates", "threads"):
                con.execute(f"DROP TABLE IF EXISTS {t}")
        con.executescript(SCHEMA)
        con.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        con.commit()
    finally:
        con.close()


def insert_post(con, p, personas, created_at=None):
    """p: {head, title, body, author_ip, op_stance, counter_stance, third_stance}
    personas: [{num, ip, trait, stance}]"""
    cur = con.execute(
        "INSERT INTO posts (head, title, body, author_ip, op_stance, counter_stance, third_stance, views, up, down, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (p["head"], p["title"], p["body"], p["author_ip"], p["op_stance"], p["counter_stance"], p["third_stance"],
         p.get("views", 0), p.get("up", 0), p.get("down", 0), created_at or time.time()))
    pid = cur.lastrowid
    for s in personas:
        con.execute("INSERT INTO personas (post_id, num, ip, trait, stance) VALUES (?,?,?,?,?)",
                    (pid, s["num"], s["ip"], s["trait"], s["stance"]))
    return pid


def insert_comment(con, post_id, parent_id, author, num, ip, content, created_at=None, up=0, down=0):
    cur = con.execute(
        "INSERT INTO comments (post_id, parent_id, author, num, ip, content, up, down, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (post_id, parent_id, author, num, ip, content, up, down, created_at or time.time()))
    return cur.lastrowid


def load_seed():
    """게시글이 하나도 없으면 seed/posts.json의 시드 게시글(댓글 포함)을 등록한다. 등록한 개수를 반환."""
    if not os.path.exists(SEED_PATH):
        return 0
    with open(SEED_PATH, encoding="utf-8") as f:
        items = json.load(f)
    with connect() as con:
        if con.execute("SELECT COUNT(*) FROM posts").fetchone()[0]:
            return 0
        now = time.time()
        n = len(items)
        for i, it in enumerate(items):
            # 오래된 글부터 등록해 최신 글이 위로 오게 한다. 시각과 조회·추천은 살아 있는 게시판처럼 보이도록 채운다.
            t0 = now - (n - i) * random.uniform(1800, 5400)
            p = dict(it["post"], views=random.randint(40, 400), up=random.randint(1, 25), down=random.randint(0, 6))
            pid = insert_post(con, p, it["personas"], created_at=t0)
            ids = {}
            t = t0 + random.uniform(30, 120)
            for c in it["comments"]:
                t += random.uniform(15, 140)
                parent = ids.get(c.get("parent"))
                ids[c["key"]] = insert_comment(con, pid, parent, c["author"], c.get("num"), c["ip"], c["content"],
                                               created_at=min(t, now - 60), up=random.choice([0, 0, 0, 1, 2, 3, 5, 8]),
                                               down=random.choice([0, 0, 0, 1, 2, 4]))
        return n
