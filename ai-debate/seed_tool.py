"""샘플 스레드(seed/threads.json) 만들기.

  python seed_tool.py generate "주제1" "주제2" ...   에이전트로 토론을 생성해 seed에 추가
  python seed_tool.py export                                         현재 DB의 스레드를 seed로 내보내기(덮어쓰기)
"""
import json
import os
import sys

import agent
import db

SEED = db.SEED_PATH


def load():
    if os.path.exists(SEED):
        with open(SEED, encoding="utf-8") as f:
            return json.load(f)
    return []


def save(items):
    os.makedirs(os.path.dirname(SEED), exist_ok=True)
    with open(SEED, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    print(f"{len(items)}개 저장: {SEED}")


def generate(topics):
    items = load()
    for topic in topics:
        print(f"생성 중: {topic}")
        gen = agent.generate_debate(topic, print)
        if gen.get("refused"):
            print("  거절됨:", gen["reason"])
            continue
        first, debates = agent.arrange(gen)
        items.append({"title": gen["title"], "a_label": gen["a_label"], "b_label": gen["b_label"],
                      "first_side": first, "debates": debates})
        save(items)


def export():
    with db.connect() as con:
        out = []
        for t in con.execute("SELECT * FROM threads WHERE status='ready' ORDER BY id"):
            ds = [dict(d) for d in con.execute(
                "SELECT seq, side, kind, content, source, is_fact FROM debates WHERE thread_id=? ORDER BY seq", (t["id"],))]
            out.append({"title": t["title"], "a_label": t["a_label"], "b_label": t["b_label"],
                        "first_side": t["first_side"], "debates": ds})
    save(out)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "generate" and len(args) > 1:
        generate(args[1:])
    elif args and args[0] == "export":
        db.init()
        export()
    else:
        print(__doc__)
