"""시드 게시글(seed/posts.json) 만들기. 실제 에이전트(kiro-cli)로 글과 첫 키배 댓글을 생성한다.

  python seed_tool.py "탕수육 부먹 vs 찍먹" "민트초코" ...     주제마다 게시글 + 키배 댓글을 생성해 seed에 추가
"""
import json
import os
import sys
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "seed.db")   # 실제 DB는 건드리지 않는다

import agent  # noqa: E402
import board  # noqa: E402
import db  # noqa: E402

SEED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed", "posts.json")


def load():
    if os.path.exists(SEED):
        with open(SEED, encoding="utf-8") as f:
            return json.load(f)
    return []


def save(items):
    os.makedirs(os.path.dirname(SEED), exist_ok=True)
    with open(SEED, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    print(f"{len(items)}개 저장: {SEED}")


def generate(topic):
    res = agent.write_post(topic)
    if res.get("refused"):
        print("  거절됨:", res["reason"])
        return None
    author = board.random_ip()
    post = dict(res, author_ip=author)
    personas = board.make_personas(post, author)
    with db.connect() as con:
        pid = db.insert_post(con, post, personas)
    show = lambda ev, c: print(f"  ㅇㅇ({c['ip']}): {c['content']}")
    board.run_round(pid, "first", [], show)
    board.run_round(pid, "more", [], show)
    with db.connect() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM comments WHERE post_id=? ORDER BY id", (pid,))]
    comments = [{"key": r["id"], "parent": r["parent_id"], "author": r["author"], "num": r["num"],
                 "ip": r["ip"], "content": r["content"]} for r in rows]
    keep = ("head", "title", "body", "author_ip", "op_stance", "counter_stance", "third_stance")
    return {"post": {k: post[k] for k in keep}, "personas": personas, "comments": comments}


if __name__ == "__main__":
    topics = sys.argv[1:]
    if not topics:
        print(__doc__)
        sys.exit(0)
    db.init()
    items = load()
    for t in topics:
        print(f"생성 중: {t}")
        it = generate(t)
        if it:
            print(f"  제목: {it['post']['title']}")
            items.append(it)
            save(items)
