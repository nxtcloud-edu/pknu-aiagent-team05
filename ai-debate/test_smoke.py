"""가짜 에이전트로 전체 흐름을 확인하는 스모크 테스트. 실행: python test_smoke.py
(에이전트 호출 함수 agent.ask만 테스트 코드로 대체한다. 앱에는 모의 모드가 없다.)"""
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

import agent  # noqa: E402
import db  # noqa: E402


def part(text, src=None):
    return {"text": text, "source": src, "is_fact": bool(src)}


def fake_ask(prompt):
    if "토론 주제 분류기" in prompt:  # 쟁점 매칭: 제목이 같으면 일치
        topic = prompt.split("[입력 주제]\n")[1].split("\n")[0]
        for line in prompt.split("[기존 스레드]\n")[1].split("\n\n")[0].split("\n"):
            m = re.match(r"(\d+): (.*) \(A=", line)
            if m and m.group(2) == topic:
                return json.dumps({"match_id": int(m.group(1))})
        return '앞뒤 설명 {"match_id": null} 뒤 설명'
    topic = prompt.split("[주제]\n")[1].split("\n")[0]
    if "금지어" in topic:
        return '{"refused": true, "reason": "테스트 거절"}'
    d = {"refused": False, "title": topic, "a_label": "찬성", "b_label": "반대"}
    for k in agent.KEYS:
        d[k] = part(f"{k} 발언입니다. 두 번째 문장입니다.", "https://example.com/" + k if k == "a_claim" else None)
    return "검색 중...\n```json\n" + json.dumps(d, ensure_ascii=False) + "\n```"


agent.ask = fake_ask

gen = agent.generate_debate("샘플 주제입니다 확인")
first, debates = agent.arrange(gen, "B")
with open(os.environ["SEED_PATH"], "w", encoding="utf-8") as f:
    json.dump([{"title": "샘플 스레드", "a_label": "찬성", "b_label": "반대", "first_side": first, "debates": debates}], f)

import server  # noqa: E402

db.init()
assert db.load_seed() == 1 and db.load_seed() == 0  # 비어 있을 때만 등록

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
    return r.status, raw if "event-stream" in r.headers.get("Content-Type", "") else json.loads(raw)


# 샘플 스레드: 6발언, 먼저 말하는 쪽 B, 약점 저격이 마지막 두 발언
st, d = call("GET", "/threads/1")
assert [x["side"] for x in d["debates"]] == list("BABABA") and [x["kind"] for x in d["debates"]][4:] == ["attack"] * 2
assert [x["seq"] for x in d["debates"]] == [1, 2, 3, 4, 5, 6]

# 엔진 선택 API는 없다
assert call("GET", "/engines")[0] == 404 and call("PUT", "/engine", {"id": "kiro"})[0] == 404

# 새 주제 생성 (JSON 앞뒤에 설명이 붙어도 파싱)
st, raw = call("POST", "/threads", {"topic": "대학 수업 출석을 의무화해야 한다"})
assert st == 200 and "event: done" in raw, raw
tid = 2
debs = call("GET", f"/threads/{tid}")[1]["debates"]
assert len(debs) == 6 and sum(1 for x in debs if x["source"]) == 1

# 결과 보기: 투표 없이 조회 가능, 기록 없음. 선택이 없으면 빛나는 발언도 없다
r = call("GET", f"/threads/{tid}/result")[1]
assert r["participants"] == 0 and r["before"] is None and r["influence_top"] == []

# 투표 → 재투표. 같은 사람이 반복해도 막지 않는다
cases = [("A", "B", 2, "20대", "남성"), ("A", "A", 2, "20대", "여성"), ("B", "A", 6, "30대", None), ("A", "A", None, None, None)]
for choice, final, infl, age, gender in cases:
    st, v = call("POST", f"/threads/{tid}/vote", {"choice": choice, "age_group": age, "gender": gender})
    assert st == 200
    assert call("PATCH", f"/votes/{v['vote_id']}", {"choice": final, "influence_seq": infl})[0] == 200
    assert call("PATCH", f"/votes/{v['vote_id']}", {"choice": final})[0] == 409  # 완료된 투표는 수정 불가
st, v = call("POST", f"/threads/{tid}/vote", {"choice": "A"})
assert call("PATCH", f"/votes/{v['vote_id']}", {"choice": "A", "influence_seq": 99})[0] == 400

r = call("GET", f"/threads/{tid}/result")[1]
assert r["participants"] == 4  # 첫 선택만 한 투표는 집계하지 않음
assert r["before"]["A"] == 0.75 and r["after"]["A"] == 0.75 and r["changed_ratio"] == 0.5
assert r["influence_counts"] == {"1": 0, "2": 2, "3": 0, "4": 0, "5": 0, "6": 1}
assert r["influence_top"] == [2]  # "없음"(1건)은 최다 계산에서 제외

# 동률이면 모두 빛난다
st, v = call("POST", f"/threads/{tid}/vote", {"choice": "A"})
call("PATCH", f"/votes/{v['vote_id']}", {"choice": "A", "influence_seq": 6})
assert call("GET", f"/threads/{tid}/result")[1]["influence_top"] == [2, 6]

# 그룹별 전후 막대: 응답 안 함 포함, 인원 0인 그룹도 목록에 있음
ages = {a["label"]: a for a in call("GET", f"/threads/{tid}/result")[1]["ages"]}
assert ages["20대"]["n"] == 2 and ages["20대"]["before"]["A"] == 1.0 and ages["20대"]["after"]["A"] == 0.5
assert ages["응답 안 함"]["n"] == 2 and ages["10대"]["n"] == 0 and ages["10대"]["before"] is None
genders = {g["label"]: g for g in call("GET", f"/threads/{tid}/result")[1]["genders"]}
assert genders["응답 안 함"]["n"] == 3 and genders["남성"]["n"] == 1

# 목록: 개인 상태 없음, 참여 인원만
ths = call("GET", "/threads")[1]["threads"]
assert all("my_state" not in t for t in ths) and {t["id"]: t["participants"] for t in ths}[tid] == 5

# 같은 쟁점 연결, 거절, 개인정보
st, raw = call("POST", "/threads", {"topic": "대학 수업 출석을 의무화해야 한다"})
assert '"matched": true' in raw
st, raw = call("POST", "/threads", {"topic": "금지어 포함 주제입니다"})
assert "event: error" in raw and "테스트 거절" in raw
assert call("POST", "/threads", {"topic": "내 번호는 010-1234-5678 입니다"})[0] == 422
assert len(call("GET", "/threads")[1]["threads"]) == 2  # 거절된 주제는 스레드를 만들지 않음
print("OK")
