"""AI 찬반 토론 서비스 API 서버 (표준 라이브러리만 사용).

실행: python server.py   (환경 변수는 README.md 참고)
"""
import hashlib
import hmac
import json
import mimetypes
import os
import random
import re
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import agent
import db
from acp_client import AcpError

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "static")

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8000"))
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")
TRUST_PROXY = os.environ.get("TRUST_PROXY", "") == "1"
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "") == "1"
IP_VOTE_LIMIT = int(os.environ.get("IP_VOTE_LIMIT", "50"))       # 24시간·스레드당 (발표 청중 수보다 크게)
RATE_PER_MIN = int(os.environ.get("RATE_PER_MIN", "300"))        # IP당 전체 요청
WRITE_PER_MIN = int(os.environ.get("WRITE_PER_MIN", "60"))       # IP당 쓰기 요청
CREATE_PER_HOUR = int(os.environ.get("CREATE_PER_HOUR", "5"))    # 사용자당 새 주제 생성
MAX_WAITING = int(os.environ.get("MAX_WAITING", "3"))            # 생성 대기열 상한
MIN_GROUP = 10                                                    # 집단 비율 표시 최소 인원
COOKIE_MAX_AGE = 180 * 86400

AGE_GROUPS = {"10대", "20대", "30대", "40대", "50대", "60대 이상"}
GENDERS = {"남성", "여성", "기타"}

# ---------- 비밀키 (IP 해시용) ----------
def _load_secret():
    env = os.environ.get("HMAC_SECRET")
    if env:
        return env.encode()
    path = os.path.join(db.DATA_DIR, "hmac.key")
    os.makedirs(db.DATA_DIR, exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip().encode()


SECRET = _load_secret()


def hash_ip(ip):
    return hmac.new(SECRET, ip.encode(), hashlib.sha256).hexdigest()


# ---------- 속도 제한 ----------
_rate = defaultdict(deque)
_rate_lock = threading.Lock()


def rate_ok(key, limit, window=60):
    now = time.time()
    with _rate_lock:
        q = _rate[key]
        while q and q[0] < now - window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


# ---------- 생성 직렬화 ----------
create_lock = threading.Lock()
_waiting = 0
_waiting_lock = threading.Lock()

PII_PATTERNS = [
    re.compile(r"\b01[016789][-\s]?\d{3,4}[-\s]?\d{4}\b"),        # 휴대폰
    re.compile(r"\b\d{6}[-\s]?[1-4]\d{6}\b"),                      # 주민등록번호
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),                        # 이메일
]


def now():
    return int(time.time())


class ApiError(Exception):
    def __init__(self, status, message, **extra):
        self.status, self.message, self.extra = status, message, extra


# ---------- 도메인 로직 ----------
def thread_row(con, tid, include_hidden=False):
    row = con.execute("SELECT * FROM threads WHERE id=?", (tid,)).fetchone()
    if not row or (row["status"] != "ready" and not include_hidden):
        raise ApiError(404, "스레드를 찾을 수 없어요")
    return row


def thread_json(row):
    return {"id": row["id"], "title": row["title"], "a_label": row["a_label"],
            "b_label": row["b_label"], "first_side": row["first_side"], "created_at": row["created_at"]}


def my_vote(con, tid, anon):
    return con.execute("SELECT * FROM votes WHERE thread_id=? AND anon_id=?", (tid, anon)).fetchone()


def vote_state(v):
    return v["status"] if v else "none"


def debates_json(con, tid):
    rows = con.execute("SELECT * FROM debates WHERE thread_id=? ORDER BY seq", (tid,)).fetchall()
    return [{"seq": r["seq"], "side": r["side"], "kind": r["kind"], "content": r["content"],
             "source": r["source"], "type": "fact" if r["is_fact"] else "opinion"} for r in rows]


def ratio(n, total):
    return round(n / total, 4) if total else None


def compute_result(con, tid):
    rows = con.execute("SELECT first_choice, final_choice FROM votes "
                       "WHERE thread_id=? AND status='done' AND excluded=0", (tid,)).fetchall()
    n = len(rows)
    first_a = sum(1 for r in rows if r["first_choice"] == "A")
    final_a = sum(1 for r in rows if r["final_choice"] == "A")
    changed = sum(1 for r in rows if r["first_choice"] != r["final_choice"])
    return {
        "participants": n,
        "before": {"A": ratio(first_a, n), "B": ratio(n - first_a, n)},
        "after": {"A": ratio(final_a, n), "B": ratio(n - final_a, n)},
        "changed_ratio": ratio(changed, n),
    }


def list_threads(anon):
    with db.connect() as con:
        rows = con.execute(
            "SELECT t.*, "
            " (SELECT COUNT(*) FROM votes v WHERE v.thread_id=t.id AND v.status='done' AND v.excluded=0) AS n,"
            " (SELECT status FROM votes v WHERE v.thread_id=t.id AND v.anon_id=?) AS mine "
            "FROM threads t WHERE t.status='ready' ORDER BY t.id DESC", (anon,)).fetchall()
        return [dict(thread_json(r), participants=r["n"], my_state=r["mine"] or "none") for r in rows]


def thread_detail(anon, tid):
    with db.connect() as con:
        t = thread_row(con, tid)
        v = my_vote(con, tid, anon)
        state = vote_state(v)
        out = {"thread": thread_json(t), "state": state,
               "my": {"first_choice": v["first_choice"], "final_choice": v["final_choice"],
                      "influence_seq": v["influence_seq"]} if v else None}
        if state != "none":  # 투표(또는 포기) 후에만 토론을 공개
            out["debates"] = debates_json(con, tid)
        return out


def cast_first_vote(anon, ip, tid, body):
    choice = body.get("choice")
    if choice not in ("A", "B"):
        raise ApiError(400, "choice는 A 또는 B여야 해요")
    age, gender = body.get("age_group"), body.get("gender")
    age = age if age in AGE_GROUPS else None        # 응답 안 함·14세 미만은 저장하지 않음
    gender = gender if gender in GENDERS else None
    iph = hash_ip(ip)
    ts = now()
    with db.connect() as con:
        thread_row(con, tid)
        v = my_vote(con, tid, anon)
        if v:
            if v["status"] == "skipped":
                raise ApiError(409, "결과를 확인한 주제에는 투표할 수 없어요")
            return {"state": v["status"], "first_choice": v["first_choice"], "already": True}
        recent = con.execute("SELECT COUNT(*) FROM votes WHERE thread_id=? AND ip_hash=? AND created_at>?",
                             (tid, iph, ts - 86400)).fetchone()[0]
        excluded = 1 if recent >= IP_VOTE_LIMIT else 0
        try:
            con.execute("INSERT INTO votes (thread_id, anon_id, first_choice, age_group, gender, status, "
                        "ip_hash, excluded, created_at, updated_at) VALUES (?,?,?,?,?,'first',?,?,?,?)",
                        (tid, anon, choice, age, gender, iph, excluded, ts, ts))
        except sqlite3.IntegrityError:  # 동시 요청: 이미 저장됨
            v = my_vote(con, tid, anon)
            return {"state": v["status"], "first_choice": v["first_choice"], "already": True}
        return {"state": "first", "first_choice": choice, "already": False}


def cast_final_vote(anon, tid, body):
    choice = body.get("choice")
    if choice not in ("A", "B"):
        raise ApiError(400, "choice는 A 또는 B여야 해요")
    infl = body.get("influence_seq")
    with db.connect() as con:
        thread_row(con, tid)
        v = my_vote(con, tid, anon)
        if not v or v["status"] == "skipped":
            raise ApiError(409, "최초 선택을 먼저 해야 해요")
        if v["status"] == "done":
            return {"state": "done", "already": True}
        if infl is not None:
            ok = con.execute("SELECT 1 FROM debates WHERE thread_id=? AND seq=?", (tid, infl)).fetchone()
            if not isinstance(infl, int) or not ok:
                raise ApiError(400, "잘못된 발언이에요")
        cur = con.execute("UPDATE votes SET final_choice=?, influence_seq=?, status='done', updated_at=? "
                          "WHERE thread_id=? AND anon_id=? AND status='first'",
                          (choice, infl, now(), tid, anon))
        return {"state": "done", "already": cur.rowcount == 0}


def skip_vote(anon, ip, tid):
    ts = now()
    with db.connect() as con:
        thread_row(con, tid)
        v = my_vote(con, tid, anon)
        if v:
            if v["status"] == "skipped":
                return {"state": "skipped"}
            raise ApiError(409, "이미 투표를 시작해서 결과 보기로 포기할 수 없어요")
        try:
            con.execute("INSERT INTO votes (thread_id, anon_id, status, ip_hash, excluded, created_at, updated_at) "
                        "VALUES (?,?,'skipped',?,1,?,?)", (tid, anon, hash_ip(ip), ts, ts))
        except sqlite3.IntegrityError:
            v = my_vote(con, tid, anon)
            if v["status"] != "skipped":
                raise ApiError(409, "이미 투표를 시작해서 결과 보기로 포기할 수 없어요")
        return {"state": "skipped"}


def get_result(anon, tid):
    with db.connect() as con:
        thread_row(con, tid)
        v = my_vote(con, tid, anon)
        if not v or v["status"] not in ("done", "skipped"):
            raise ApiError(403, "투표를 마치거나 '결과 보기'를 선택한 뒤에 볼 수 있어요")
        res = compute_result(con, tid)
        res["state"] = v["status"]
        res["my"] = {"first_choice": v["first_choice"], "final_choice": v["final_choice"]}
        res["debates"] = debates_json(con, tid)
        return res


def public_candidates(con):
    rows = con.execute("SELECT id, title, a_label, b_label FROM threads WHERE status='ready'").fetchall()
    return [dict(r) for r in rows]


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
    """emit(event, data). 한 번에 하나씩 처리하며, 성공 시 완성된 스레드만 저장한다."""
    global _waiting
    with _waiting_lock:
        if _waiting >= MAX_WAITING:
            raise ApiError(429, "지금 생성 요청이 많아요. 잠시 후 다시 시도해 주세요")
        _waiting += 1
    try:
        if create_lock.locked():
            emit("status", {"message": "앞선 생성 요청을 기다리는 중"})
        with create_lock:
            emit("status", {"message": "비슷한 토론이 있는지 확인하는 중"})
            with db.connect() as con:
                cands = public_candidates(con)
            mid = agent.match_thread(topic, cands)
            if mid is not None:
                with db.connect() as con:
                    t = thread_json(thread_row(con, mid))
                return {"thread": t, "matched": True}
            emit("status", {"message": "주제를 검토하고 토론을 만드는 중 (최대 1~2분)"})
            gen = agent.generate_debate(topic, lambda m: emit("status", {"message": m}))
            if gen.get("refused"):
                raise ApiError(422, "이 주제는 토론으로 만들 수 없어요: " + gen["reason"])
            first = random.choice("AB")
            second = "B" if first == "A" else "A"
            order = [(first, "claim"), (second, "claim"), (first, "rebuttal"), (second, "rebuttal")]
            with db.connect() as con:
                cur = con.execute("INSERT INTO threads (title, a_label, b_label, first_side, status, created_at) "
                                  "VALUES (?,?,?,?,'ready',?)",
                                  (gen["title"], gen["a_label"], gen["b_label"], first, now()))
                tid = cur.lastrowid
                for seq, (side, kind) in enumerate(order, 1):
                    p = gen["parts"][f"{side.lower()}_{'claim' if kind == 'claim' else 'rebuttal'}"]
                    con.execute("INSERT INTO debates (thread_id, seq, side, kind, content, source, is_fact) "
                                "VALUES (?,?,?,?,?,?,?)",
                                (tid, seq, side, kind, p["text"], p["source"], int(p["is_fact"])))
                t = thread_json(thread_row(con, tid))
            return {"thread": t, "matched": False}
    finally:
        with _waiting_lock:
            _waiting -= 1


# ---------- 운영자 ----------
def admin_analytics(tid):
    with db.connect() as con:
        t = thread_row(con, tid, include_hidden=True)
        rows = con.execute("SELECT * FROM votes WHERE thread_id=? AND status='done' AND excluded=0", (tid,)).fetchall()
        started = con.execute("SELECT COUNT(*) FROM votes WHERE thread_id=? AND first_choice IS NOT NULL",
                              (tid,)).fetchone()[0]
        skipped = con.execute("SELECT COUNT(*) FROM votes WHERE thread_id=? AND status='skipped'", (tid,)).fetchone()[0]
        deb = {d["seq"]: d for d in debates_json(con, tid)}

    def group(key):
        out = {}
        for name in sorted({r[key] for r in rows if r[key]}):
            g = [r for r in rows if r[key] == name]
            if len(g) < MIN_GROUP:
                out[name] = {"n": len(g), "suppressed": True}
                continue
            out[name] = {"n": len(g),
                         "before_A": ratio(sum(r["first_choice"] == "A" for r in g), len(g)),
                         "after_A": ratio(sum(r["final_choice"] == "A" for r in g), len(g)),
                         "changed": ratio(sum(r["first_choice"] != r["final_choice"] for r in g), len(g))}
        return out

    infl = defaultdict(int)
    for r in rows:
        if r["influence_seq"]:
            infl[r["influence_seq"]] += 1
    rank = sorted(({"seq": s, "count": c, "side": deb[s]["side"], "kind": deb[s]["kind"],
                    "content": deb[s]["content"]} for s, c in infl.items()), key=lambda x: -x["count"])
    return {"thread": thread_json(t), "status": t["status"], "result": compute_result_rows(rows),
            "by_age": group("age_group"), "by_gender": group("gender"), "influence_rank": rank,
            "dropout_rate": ratio(started - len(rows), started) if started else None,
            "skipped": skipped, "min_group_size": MIN_GROUP}


def compute_result_rows(rows):
    n = len(rows)
    return {"participants": n, "changed_ratio": ratio(sum(r["first_choice"] != r["final_choice"] for r in rows), n)}


def admin_set_status(tid, status):
    with db.connect() as con:
        thread_row(con, tid, include_hidden=True)
        con.execute("UPDATE threads SET status=? WHERE id=?", (status, tid))
    return {"id": tid, "status": status}


def admin_list():
    with db.connect() as con:
        rows = con.execute("SELECT id, title, status FROM threads ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


# ---------- HTTP ----------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "DebateServer/1.0"

    def log_message(self, fmt, *args):
        pass

    # --- 공통 ---
    def client_ip(self):
        if TRUST_PROXY:
            xff = self.headers.get("X-Forwarded-For", "")
            if xff:
                return xff.split(",")[0].strip()
        return self.client_address[0]

    def setup_anon(self):
        jar = cookies.SimpleCookie(self.headers.get("Cookie", ""))
        val = jar["anon_id"].value if "anon_id" in jar else ""
        self.new_cookie = False
        if not re.fullmatch(r"[A-Za-z0-9_-]{20,64}", val):
            val = secrets.token_urlsafe(24)
            self.new_cookie = True
        self.anon = val

    def end_headers_with_cookie(self):
        if self.new_cookie:
            c = f"anon_id={self.anon}; Max-Age={COOKIE_MAX_AGE}; Path=/; HttpOnly; SameSite=Lax"
            if COOKIE_SECURE:
                c += "; Secure"
            self.send_header("Set-Cookie", c)
        self.end_headers()

    def send_json(self, status, obj):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers_with_cookie()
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

    def require_admin(self):
        tok = self.headers.get("X-Admin-Token", "")
        if not ADMIN_TOKEN or not hmac.compare_digest(tok, ADMIN_TOKEN):
            raise ApiError(403, "운영자 권한이 필요해요")

    def handle_any(self, method):
        self.setup_anon()
        ip = self.client_ip()
        path = urlparse(self.path).path
        try:
            if not rate_ok(("all", ip), RATE_PER_MIN):
                raise ApiError(429, "요청이 너무 많아요. 잠시 후 다시 시도해 주세요")
            if method != "GET" and not rate_ok(("w", ip), WRITE_PER_MIN):
                raise ApiError(429, "요청이 너무 많아요. 잠시 후 다시 시도해 주세요")
            if path.startswith("/api/") or path.startswith("/admin/"):
                self.route(method, path.removeprefix("/api"), ip)
            elif method == "GET":
                self.serve_static(path)
            else:
                raise ApiError(404, "not found")
        except ApiError as e:
            self.send_json(e.status, dict(error=e.message, **e.extra))
        except AcpError as e:
            self.send_json(502, {"error": "에이전트 오류로 생성하지 못했어요. 잠시 후 다시 시도해 주세요.", "detail": str(e)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa
            self.send_json(500, {"error": "서버 오류가 발생했어요", "detail": type(e).__name__})

    def route(self, method, path, ip):
        m = lambda p: re.fullmatch(p, path)
        if path == "/threads" and method == "GET":
            return self.send_json(200, {"threads": list_threads(self.anon)})
        if path == "/threads/match" and method == "POST":
            topic = validate_topic(self.read_body().get("topic"))
            return self.send_json(200, match_only(topic))
        if path == "/threads" and method == "POST":
            return self.create_stream(self.read_body())
        mm = m(r"/threads/(\d+)(?:/(vote|skip|result))?")
        if mm:
            tid, sub = int(mm.group(1)), mm.group(2)
            if sub is None and method == "GET":
                return self.send_json(200, thread_detail(self.anon, tid))
            if sub == "vote" and method == "POST":
                return self.send_json(200, cast_first_vote(self.anon, ip, tid, self.read_body()))
            if sub == "vote" and method == "PATCH":
                return self.send_json(200, cast_final_vote(self.anon, tid, self.read_body()))
            if sub == "skip" and method == "POST":
                return self.send_json(200, skip_vote(self.anon, ip, tid))
            if sub == "result" and method == "GET":
                return self.send_json(200, get_result(self.anon, tid))
        # 운영자
        if path == "/admin/threads" and method == "GET":
            self.require_admin()
            return self.send_json(200, {"threads": admin_list()})
        mm = m(r"/admin/threads/(\d+)/(hide|unhide|analytics)")
        if mm:
            self.require_admin()
            tid, act = int(mm.group(1)), mm.group(2)
            if act == "analytics" and method == "GET":
                return self.send_json(200, admin_analytics(tid))
            if act in ("hide", "unhide") and method == "POST":
                return self.send_json(200, admin_set_status(tid, "hidden" if act == "hide" else "ready"))
        raise ApiError(404, "not found")

    def create_stream(self, body):
        topic = validate_topic(body.get("topic"))
        if not rate_ok(("create", self.anon), CREATE_PER_HOUR, 3600):
            raise ApiError(429, "새 주제는 한 시간에 몇 번만 만들 수 있어요")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers_with_cookie()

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
            emit("error", {"error": "에이전트 오류로 생성하지 못했어요. 잠시 후 다시 시도해 주세요.", "detail": str(e)})
        except Exception as e:  # noqa
            emit("error", {"error": "서버 오류로 생성하지 못했어요. 다시 시도해 주세요.", "detail": type(e).__name__})

    def serve_static(self, path):
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        full = os.path.normpath(os.path.join(STATIC, rel))
        if not full.startswith(STATIC + os.sep) or not os.path.isfile(full):
            raise ApiError(404, "not found")
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", (mimetypes.guess_type(full)[0] or "application/octet-stream") + "; charset=utf-8"
                         if full.endswith((".html", ".js", ".css")) else (mimetypes.guess_type(full)[0] or "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers_with_cookie()
        self.wfile.write(data)

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

    def do_PATCH(self):
        self.handle_any("PATCH")


def main():
    db.init()
    db.purge_ip_hashes()

    def purger():
        while True:
            time.sleep(3600)
            try:
                db.purge_ip_hashes()
            except Exception:
                pass

    threading.Thread(target=purger, daemon=True).start()
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    mode = "mock" if agent.MOCK else os.environ.get("AGENT_CMD", "kiro-cli acp")
    print(f"serving on http://{HOST}:{PORT}  (agent: {mode})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
