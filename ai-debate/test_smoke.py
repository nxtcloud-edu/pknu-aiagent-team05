"""모의 에이전트로 전체 흐름을 확인하는 스모크 테스트. 실행: python test_smoke.py"""
import json
import os
import tempfile
import threading
import urllib.request
import urllib.error

os.environ["AGENT_MODE"] = "mock"
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["ADMIN_TOKEN"] = "adm"
os.environ["IP_VOTE_LIMIT"] = "2"
import db, server  # noqa

db.init()
srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}/api"


class Client:
    def __init__(self):
        self.cookie = ""

    def call(self, method, path, body=None, headers=None):
        req = urllib.request.Request(base + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", "Cookie": self.cookie, **(headers or {})})
        try:
            r = urllib.request.urlopen(req)
        except urllib.error.HTTPError as e:
            r = e
        sc = r.headers.get("Set-Cookie")
        if sc:
            self.cookie = sc.split(";")[0]
        raw = r.read().decode()
        return r.status, raw if "event-stream" in r.headers.get("Content-Type", "") else json.loads(raw)


c = Client()
st, raw = c.call("POST", "/threads", {"topic": "대학 수업 출석을 의무화해야 한다"})
assert st == 200 and "event: done" in raw, raw
tid = 1
st, d = c.call("GET", f"/threads/{tid}")
assert d["state"] == "none" and "debates" not in d
assert c.call("GET", f"/threads/{tid}/result")[0] == 403
assert c.call("POST", f"/threads/{tid}/vote", {"choice": "A", "age_group": "20대"})[0] == 200
assert c.call("POST", f"/threads/{tid}/vote", {"choice": "B"})[1]["first_choice"] == "A"  # 고정
assert c.call("POST", f"/threads/{tid}/skip")[0] == 409
st, d = c.call("GET", f"/threads/{tid}")
assert len(d["debates"]) == 4
assert c.call("PATCH", f"/threads/{tid}/vote", {"choice": "B", "influence_seq": 2})[0] == 200
st, r = c.call("GET", f"/threads/{tid}/result")
assert r["participants"] == 1 and r["changed_ratio"] == 1.0

# 같은 쟁점 연결
st, raw = c.call("POST", "/threads", {"topic": "대학 수업 출석을 의무화해야 한다"})
assert '"matched": true' in raw
# 결과 보기 포기
c2 = Client()
assert c2.call("POST", f"/threads/{tid}/skip")[0] == 200
assert c2.call("POST", f"/threads/{tid}/vote", {"choice": "A"})[0] == 409
assert c2.call("GET", f"/threads/{tid}/result")[1]["participants"] == 1
# IP 상한(2) 초과분 통계 제외: c(1) + c2 skip(1) 이미 2건 → 다음 투표는 제외
c3 = Client()
c3.call("POST", f"/threads/{tid}/vote", {"choice": "A"})
c3.call("PATCH", f"/threads/{tid}/vote", {"choice": "A"})
assert c3.call("GET", f"/threads/{tid}/result")[1]["participants"] == 1
# 개인정보 거절, 운영자
assert c.call("POST", "/threads", {"topic": "내 번호는 010-1234-5678 입니다"})[0] == 422
assert c.call("GET", "/admin/threads")[0] == 403
assert c.call("GET", f"/admin/threads/{tid}/analytics", headers={"X-Admin-Token": "adm"})[0] == 200
assert c.call("POST", f"/admin/threads/{tid}/hide", headers={"X-Admin-Token": "adm"})[0] == 200
assert c.call("GET", "/threads")[1]["threads"] == []
print("OK")
