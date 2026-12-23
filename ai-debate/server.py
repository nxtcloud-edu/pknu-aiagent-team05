"""AI 찬반 토론 서비스 API 서버 (표준 라이브러리만 사용, 로컬 실행용).

실행: python server.py
"""
import json
import mimetypes
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import agent
import db
from acp_client import AcpError

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "static")
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))

AGE_ORDER = ["10대", "20대", "30대", "40대", "50대", "60대 이상"]
GENDER_ORDER = ["남성", "여성", "기타"]
NO_ANSWER = "응답 안 함"

create_lock = threading.Lock()  # 새 주제 생성은 한 번에 하나씩 (같은 쟁점 중복 생성 방지)

PII_PATTERNS = [
    re.compile(r"\b01[016789][-\s]?\d{3,4}[-\s]?\d{4}\b"),   # 휴대폰
    re.compile(r"\b\d{6}[-\s]?[1-4]\d{6}\b"),                 # 주민등록번호
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),                   # 이메일
]


class ApiError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


# ---------- 도메인 로직 ----------
def thread_row(con, tid):
    row = con.execute("SELECT * FROM threads WHERE id=? AND status='ready'", (tid,)).fetchone()
    if not row:
        raise ApiError(404, "스레드를 찾을 수 없어요")
    return row


def thread_json(row):
    return {"id": row["id"], "title": row["title"], "a_label": row["a_label"],
            "b_label": row["b_label"], "first_side": row["first_side"]}


def debates_json(con, tid):
    rows = con.execute("SELECT * FROM debates WHERE thread_id=? ORDER BY seq", (tid,)).fetchall()
    return [{"seq": r["seq"], "side": r["side"], "kind": r["kind"], "content": r["content"],
             "source": r["source"]} for r in rows]


def ratio(n, total):
    return round(n / total, 4) if total else None


def list_threads():
    with db.connect() as con:
        rows = con.execute(
            "SELECT t.*, (SELECT COUNT(*) FROM votes v WHERE v.thread_id=t.id AND v.status='done') AS n "
            "FROM threads t WHERE t.status='ready' ORDER BY t.id DESC").fetchall()
        return [dict(thread_json(r), participants=r["n"]) for r in rows]


def thread_detail(tid):
    with db.connect() as con:
        t = thread_row(con, tid)
        return {"thread": thread_json(t), "debates": debates_json(con, tid)}


def ab(rows, key):
    n = len(rows)
    a = sum(r[key] == "A" for r in rows)
    return {"A": ratio(a, n), "B": ratio(n - a, n)} if n else None


def group_stats(rows, key, order):
    """그룹별 인원과 전후 찬반 비율. '응답 안 함'도 하나의 그룹으로 포함한다."""
    labels = order + [NO_ANSWER]
    out = []
    for l in labels:
        g = [r for r in rows if (r[key] if r[key] in order else NO_ANSWER) == l]
        out.append({"label": l, "n": len(g), "before": ab(g, "first_choice"), "after": ab(g, "final_choice")})
    return out


def get_result(tid):
    with db.connect() as con:
        t = thread_row(con, tid)
        rows = con.execute("SELECT * FROM votes WHERE thread_id=? AND status='done'", (tid,)).fetchall()
        debates = debates_json(con, tid)
    n = len(rows)
    changed = sum(r["first_choice"] != r["final_choice"] for r in rows)
    counts = {d["seq"]: sum(r["influence_seq"] == d["seq"] for r in rows) for d in debates}
    top = max(counts.values(), default=0)
    return {
        "thread": thread_json(t), "debates": debates, "participants": n,
        "before": ab(rows, "first_choice"), "after": ab(rows, "final_choice"),
        "changed_ratio": ratio(changed, n),
        # 마음을 움직인 발언: 선택 수(없음 제외)와 최다 선택 발언 (동률이면 모두, 0건이면 빈 목록)
        "influence_counts": counts,
        "influence_top": [s for s, c in counts.items() if top > 0 and c == top],
        "ages": group_stats(rows, "age_group", AGE_ORDER),
        "genders": group_stats(rows, "gender", GENDER_ORDER),
    }

def cast_first_vote(tid, body):
    choice = body.get("choice")
    if choice not in ("A", "B"):
        raise ApiError(400, "choice는 A 또는 B여야 해요")
    age = body.get("age_group") if body.get("age_group") in AGE_ORDER else None   # 응답 안 함·14세 미만은 저장 안 함
    gender = body.get("gender") if body.get("gender") in GENDER_ORDER else None
    ts = int(time.time())
    with db.connect() as con:
        thread_row(con, tid)
        cur = con.execute("INSERT INTO votes (thread_id, first_choice, age_group, gender, status, created_at, updated_at) "
                          "VALUES (?,?,?,?,'first',?,?)", (tid, choice, age, gender, ts, ts))
        return {"vote_id": cur.lastrowid, "first_choice": choice}


def cast_final_vote(vote_id, body):
    choice = body.get("choice")
    if choice not in ("A", "B"):
        raise ApiError(400, "choice는 A 또는 B여야 해요")
    infl = body.get("influence_seq")
    with db.connect() as con:
        v = con.execute("SELECT * FROM votes WHERE id=?", (vote_id,)).fetchone()
        if not v:
            raise ApiError(404, "투표를 찾을 수 없어요")
        if v["status"] == "done":
            raise ApiError(409, "이미 완료된 투표예요")
        if infl is not None:
            ok = isinstance(infl, int) and con.execute("SELECT 1 FROM debates WHERE thread_id=? AND seq=?",
                                                       (v["thread_id"], infl)).fetchone()
            if not ok:
                raise ApiError(400, "잘못된 발언이에요")
        con.execute("UPDATE votes SET final_choice=?, influence_seq=?, status='done', updated_at=? WHERE id=?",
                    (choice, infl, int(time.time()), vote_id))
        return {"vote_id": vote_id, "thread_id": v["thread_id"]}


def public_candidates(con):
    return [dict(r) for r in con.execute("SELECT id, title, a_label, b_label FROM threads WHERE status='ready'")]


def match_only(topic):
    with db.connect() as con:
        cands = public_candidates(con)
    mid = agent.match_thread(topic, cands)
    if mid is None:
        return {"match": None}
    with db.connect() as con:
        return {"match": thread_json(thread_row(con, mid))}


def validate_topic(topic):
    if not isinstance(topic, str):
        raise ApiError(400, "주제를 입력해 주세요")
    topic = " ".join(topic.split())
    if not 4 <= len(topic) <= 200:
        raise ApiError(400, "주제는 4자 이상 200자 이하로 입력해 주세요")
    if any(p.search(topic) for p in PII_PATTERNS):
        raise ApiError(422, "개인정보(전화번호, 이메일 등)가 포함된 주제는 만들 수 없어요")
    return topic


def create_thread(topic, emit):
    """성공 시에만 완성된 스레드(6발언)를 저장한다."""
    if create_lock.locked():
        emit("status", {"message": "앞선 생성 요청을 기다리는 중"})
    with create_lock:
        emit("status", {"message": "비슷한 토론이 있는지 확인하는 중"})
        with db.connect() as con:
            cands = public_candidates(con)
        mid = agent.match_thread(topic, cands)
        if mid is not None:
            with db.connect() as con:
                return {"thread": thread_json(thread_row(con, mid)), "matched": True}
        emit("status", {"message": "주제를 검토하고 토론을 만드는 중 (최대 1~2분)"})
        gen = agent.generate_debate(topic, lambda m: emit("status", {"message": m}))
        if gen.get("refused"):
            raise ApiError(422, "이 주제는 토론으로 만들 수 없어요: " + gen["reason"])
        first, debates = agent.arrange(gen)
        with db.connect() as con:
            tid = db.insert_thread(con, gen["title"], gen["a_label"], gen["b_label"], first, debates)
            return {"thread": thread_json(thread_row(con, tid)), "matched": False}


# ---------- HTTP ----------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "DebateServer/2.0"

    def log_message(self, fmt, *args):
        pass

    def send_json(self, status, obj):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def read_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 20000:
            raise ApiError(413, "요청이 너무 커요")
        if not n:
            return {}
        try:
            body = json.loads(self.rfile.read(n))
        except json.JSONDecodeError:
            raise ApiError(400, "JSON 형식이 올바르지 않아요")
        if not isinstance(body, dict):
            raise ApiError(400, "JSON 객체가 필요해요")
        return body

    def handle_any(self, method):
        path = urlparse(self.path).path
        try:
            if path.startswith("/api/"):
                self.route(method, path[4:])
            elif method == "GET":
                self.serve_static(path)
            else:
                raise ApiError(404, "not found")
        except ApiError as e:
            self.send_json(e.status, {"error": e.message})
        except AcpError as e:
            self.send_json(502, {"error": f"에이전트 오류: {e}"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa
            self.send_json(500, {"error": "서버 오류가 발생했어요", "detail": type(e).__name__})

    def route(self, method, path):
        if path == "/threads" and method == "GET":
            return self.send_json(200, {"threads": list_threads()})
        if path == "/threads/match" and method == "POST":
            return self.send_json(200, match_only(validate_topic(self.read_body().get("topic"))))
        if path == "/threads" and method == "POST":
            return self.create_stream(self.read_body())
        mm = re.fullmatch(r"/threads/(\d+)(?:/(vote|result))?", path)
        if mm:
            tid, sub = int(mm.group(1)), mm.group(2)
            if sub is None and method == "GET":
                return self.send_json(200, thread_detail(tid))
            if sub == "vote" and method == "POST":
                return self.send_json(200, cast_first_vote(tid, self.read_body()))
            if sub == "result" and method == "GET":
                return self.send_json(200, get_result(tid))
        mm = re.fullmatch(r"/votes/(\d+)", path)
        if mm and method == "PATCH":
            return self.send_json(200, cast_final_vote(int(mm.group(1)), self.read_body()))
        raise ApiError(404, "not found")

    def create_stream(self, body):
        topic = validate_topic(body.get("topic"))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()

        def emit(event, data):
            try:
                self.wfile.write(f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
                self.wfile.flush()
            except OSError:
                pass

        try:
            emit("status", {"message": "요청을 받았어요"})
            emit("done", create_thread(topic, emit))
        except ApiError as e:
            emit("error", {"error": e.message, "status": e.status})
        except AcpError as e:
            emit("error", {"error": f"에이전트 오류로 생성하지 못했어요. 엔진 상태를 확인하고 다시 시도해 주세요. ({e})"})
        except Exception as e:  # noqa
            emit("error", {"error": f"서버 오류로 생성하지 못했어요. 다시 시도해 주세요. ({type(e).__name__})"})

    def serve_static(self, path):
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        full = os.path.normpath(os.path.join(STATIC, rel))
        if not full.startswith(STATIC + os.sep) or not os.path.isfile(full):
            raise ApiError(404, "not found")
        with open(full, "rb") as f:
            data = f.read()
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

    def do_PATCH(self):
        self.handle_any("PATCH")

    def do_PUT(self):
        self.handle_any("PUT")


def main():
    db.init()
    seeded = db.load_seed()
    if seeded:
        print(f"샘플 스레드 {seeded}개를 등록했어요")
    print(f"에이전트: {agent.AGENT_CMD}")
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    print(f"http://localhost:{PORT}/ 에서 실행 중 (종료: Ctrl+C)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
