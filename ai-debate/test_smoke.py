"""가짜 에이전트로 전체 흐름을 확인하는 스모크 테스트. 실행: python test_smoke.py
(에이전트 호출 부분만 테스트 코드로 대체한다. 앱에는 모의 모드가 없다.)"""
import json
import os
import re
import tempfile
import threading
import urllib.error
import urllib.request

tmp = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(tmp, "t.db")
os.environ["SEED_PATH"] = os.path.join(tmp, "seed.json")
with open(os.environ["SEED_PATH"], "w", encoding="utf-8") as f:
    json.dump([{"post": {"head": "논쟁", "title": "부먹이 진리 아님?", "body": "반박 ㄱㄱ", "author_ip": "1.229",
                         "op_stance": "부먹", "counter_stance": "찍먹", "third_stance": "안 먹음"},
                "personas": [{"num": 1, "ip": "39.7", "trait": "fact", "stance": "찍먹"},
                             {"num": 2, "ip": "118.235", "trait": "sarcasm", "stance": "부먹"}],
                "comments": [{"key": 10, "parent": None, "author": "ai", "num": 1, "ip": "39.7", "content": "찍먹이 맞음"},
                             {"key": 11, "parent": 10, "author": "ai", "num": 2, "ip": "118.235", "content": "ㄴㄴ"}]}], f)

import agent  # noqa: E402
import db  # noqa: E402


class FakeClient:
    """ACP 클라이언트 대역: 세션을 열고 프롬프트를 기록한 뒤, 정해 둔 줄들을 조각으로 나눠 돌려준다."""

    def __init__(self):
        self.prompts, self.sessions, self.fail = [], 0, False
        self.script = []

    def new_session(self):
        self.sessions += 1
        return f"s{self.sessions}", 1

    def prompt(self, sid, text, on_chunk=None, generation=None):
        self.prompts.append(text)
        if self.fail:
            from acp_client import AcpError
            raise AcpError("가짜 실패")
        out = "\n".join(self.script)
        for i in range(0, len(out), 7):      # 줄이 조각 사이에 걸쳐도 처리되는지 확인
            on_chunk(out[i:i + 7])
        return out


def fake_ask(prompt):
    topic = prompt.split("[주제]\n")[1].split("\n")[0]
    if "정치" in topic:
        return '{"refused": true, "reason": "정치 주제"}'
    return ('```json\n{"refused": false, "head": "논쟁", "title": "솔직히 %s 이거 답 정해져 있지 않음?", '
            '"body": "어제 친구랑 싸움\\n내가 맞음\\n반박 ㄱㄱ", "op_stance": "치킨", "counter_stance": "피자", '
            '"third_stance": "족발"}\n```' % topic)


fake = FakeClient()
agent._client = fake
agent.ask = fake_ask

import board  # noqa: E402
import server  # noqa: E402

db.init()
assert db.load_seed() == 1 and db.load_seed() == 0   # 비어 있을 때만 시드 등록

srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}/api"


def call(method, path, body=None):
    req = urllib.request.Request(base + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        r = urllib.request.urlopen(req)
    except urllib.error.HTTPError as e:
        r = e
    raw = r.read().decode()
    if "event-stream" in r.headers.get("Content-Type", ""):
        evs = []
        for block in raw.strip().split("\n\n"):
            ev = re.search(r"^event: (.*)$", block, re.M).group(1)
            evs.append((ev, json.loads(re.search(r"^data: (.*)$", block, re.M).group(1))))
        return r.status, evs
    return r.status, json.loads(raw)


ME = "175.223"

# 시드: 댓글 포함, 답글 관계 유지
lst = call("GET", "/posts")[1]
assert lst["total"] == 1 and lst["posts"][0]["comments"] == 2
seed = call("GET", "/posts/1")[1]
assert seed["comments"][1]["parent_id"] == seed["comments"][0]["id"]
assert "op_stance" not in seed["post"]                   # 숨은 정보는 화면에 나가지 않는다

# 글쓰기: 짧은 주제 → 디시 스타일 제목·본문, 유동 2~3명 배정
st, r = call("POST", "/posts", {"topic": "치킨 vs 피자", "ip": ME})
assert st == 200
pid = r["id"]
d = call("GET", f"/posts/{pid}")[1]
assert d["post"]["title"].startswith("솔직히 치킨 vs 피자") and "\n" in d["post"]["body"] and d["post"]["author_ip"] == ME
assert d["comments"] == [] and d["post"]["views"] == 1
with db.connect() as con:
    ps = con.execute("SELECT * FROM personas WHERE post_id=?", (pid,)).fetchall()
assert 2 <= len(ps) <= 3 and len({p["ip"] for p in ps} | {ME}) == len(ps) + 1 and len({p["trait"] for p in ps}) == len(ps)
assert ps[0]["stance"] == "피자" and ps[1]["stance"] == "치킨"   # 1번은 반대, 2번은 글쓴이 편
ip1, ip2 = ps[0]["ip"], ps[1]["ip"]

assert call("POST", "/posts", {"topic": "정치 얘기", "ip": ME})[0] == 422
assert call("POST", "/posts", {"topic": "010-1234-5678 연락 주셈", "ip": ME})[0] == 422
assert call("POST", "/posts", {"topic": "라면", "ip": "bad"})[0] == 400

# 첫 라운드: 줄 단위 파싱, 형식 오류·욕설·없는 유동 버림, n번 참조
fake.script = [
    "1|-|피자가 무조건 이김 ㅋㅋ",
    "설명 같은 잘못된 줄",
    "2|-|치킨 식어도 맛있음",
    "9|-|없는 유동",
    "1|n2|식은 치킨은 그냥 고무임",
    "2|c999|없는 댓글 대상은 일반 댓글로",
    "1|-|ㅅㅂ 이건 버려야 함",
    "2|N3|고무라니 ㄹㅇ 뇌절 ㅋㅋ",
]
st, evs = call("POST", f"/posts/{pid}/round", {"kind": "first"})
cm = [d for e, d in evs if e == "comment"]
assert [e for e, _ in evs][-1] == "done" and len(cm) == 5, evs
assert cm[2]["parent_id"] == cm[1]["id"] and cm[3]["parent_id"] is None and cm[4]["parent_id"] == cm[2]["id"]
assert cm[0]["ip"] == ip1 and cm[1]["ip"] == ip2 and all(c["author"] == "ai" for c in cm)
assert fake.prompts[-1].startswith("너는 익명 커뮤니티") and "성향:" in fake.prompts[-1]
assert call("POST", f"/posts/{pid}/round", {"kind": "first"})[1][-1][0] == "error"   # 첫 키배는 한 번만

# 사용자 댓글·답글 → 반응 라운드. 세션을 이어 써서 규칙을 다시 보내지 않는다
st, mine = call("POST", f"/posts/{pid}/comments", {"content": "피자는 식어도 맛있는데?", "ip": ME, "parent_id": cm[0]["id"]})
assert st == 200 and mine["is_op"] is True and mine["parent_id"] == cm[0]["id"]
st, other = call("POST", f"/posts/{pid}/comments", {"content": "족발이 진리", "ip": "58.140"})
assert other["is_op"] is False
assert call("POST", f"/posts/{pid}/comments", {"content": "", "ip": ME})[0] == 400
assert call("POST", f"/posts/{pid}/comments", {"content": "가" * 101, "ip": ME})[0] == 400
assert call("POST", f"/posts/{pid}/comments", {"content": "a@b.com 연락", "ip": ME})[0] == 422
assert call("POST", f"/posts/{pid}/comments", {"content": "답글", "ip": ME, "parent_id": 99999})[0] == 400

fake.script = [f"2|c{mine['id']}|글쓴이 갑자기 피자파 됨? ㅋㅋ", f"1|c{other['id']}|족발은 논점 일탈임"]
st, evs = call("POST", f"/posts/{pid}/round", {"kind": "reply", "targets": [mine["id"], other["id"]]})
cm2 = [d for e, d in evs if e == "comment"]
assert len(cm2) == 2 and cm2[0]["parent_id"] == mine["id"]
p = fake.prompts[-1]
assert not p.startswith("너는 익명") and f"c{mine['id']} [글쓴이 ㅇㅇ({ME})]" in p and "[유저 ㅇㅇ(58.140)]" in p
assert f"c{cm[0]['id']}" in p          # 직전 라운드 AI 댓글도 id와 함께 다시 알려 준다
assert fake.sessions == 1
assert call("POST", f"/posts/{pid}/round", {"kind": "reply", "targets": []})[1][-1][0] == "error"

# 추천/비추 → 다음 라운드 프롬프트에 반영
for _ in range(3):
    call("POST", f"/comments/{cm[0]['id']}/vote", {"dir": "down"})
assert call("POST", f"/comments/{cm[0]['id']}/vote", {"dir": "up"})[1] == {"up": 1, "down": 3}
assert call("POST", f"/posts/{pid}/vote", {"dir": "up"})[1] == {"up": 1, "down": 0}
assert call("POST", f"/posts/{pid}/vote", {"dir": "x"})[0] == 400
fake.script = ["1|-|비추 박혔네 ㅋㅋ", "2|-|ㄹㅇ"]
evs = call("POST", f"/posts/{pid}/round", {"kind": "more"})[1]
assert [e for e, _ in evs][-1] == "done"
assert f"c{cm[0]['id']} 추천 1 비추 3" in fake.prompts[-1] and "[게시글 반응] 추천 1" in fake.prompts[-1]

# 세션이 끊기면 새 세션으로 맥락을 다시 만들어 이어 간다
fake.fail = True
evs = call("POST", f"/posts/{pid}/round", {"kind": "more"})[1]
assert evs[-1][0] == "error" and fake.sessions == 2   # 실패하면 새 세션으로 한 번 더 시도한다
fake.fail = False
fake.script = ["1|-|다시 왔음"]
evs = call("POST", f"/posts/{pid}/round", {"kind": "more"})[1]
assert evs[-1][0] == "done" and fake.sessions == 3 and fake.prompts[-1].startswith("너는 익명") and "[지금까지 댓글]" in fake.prompts[-1]

# 진행 중이면 409
board.state(pid).lock.acquire()
assert call("POST", f"/posts/{pid}/round", {"kind": "more"})[0] == 409
assert call("GET", f"/posts/{pid}?view=0")[1]["busy"] is True
board.state(pid).lock.release()

# 저장과 목록
d = call("GET", f"/posts/{pid}?view=0")[1]
assert len(d["comments"]) == 5 + 2 + 2 + 2 + 1 and d["post"]["views"] == 1
lst = call("GET", "/posts")[1]
assert lst["posts"][0]["id"] == pid and lst["posts"][0]["comments"] == 12 and lst["posts"][0]["last_comment_at"]

# 댓글 상한
board.MAX_COMMENTS = 12
assert call("POST", f"/posts/{pid}/round", {"kind": "more"})[1][-1][0] == "error"
assert call("POST", f"/posts/{pid}/comments", {"content": "더", "ip": ME})[0] == 409
assert call("GET", f"/posts/{pid}")[1]["closed"] is True
assert call("GET", "/posts/999")[0] == 404
print("OK")
