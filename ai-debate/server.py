"""키배 갤러리 API 서버 (표준 라이브러리만 사용, 로컬 실행용).

실행: python server.py
"""
import json
import mimetypes
import os
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import agent
import board
import db
from acp_client import AcpError

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "static")
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))
MAX_USER_COMMENT = 100
PAGE_SIZE = 30

PII_PATTERNS = [
    re.compile(r"\b01[016789][-\s]?\d{3,4}[-\s]?\d{4}\b"),   # 휴대폰
    re.compile(r"\b\d{6}[-\s]?[1-4]\d{6}\b"),                 # 주민등록번호
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),                   # 이메일
]
IP_RE = re.compile(r"^\d{1,3}\.\d{1,3}$")


class ApiError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def clean_text(s, lo, hi, what):
    if not isinstance(s, str):
        raise ApiError(400, f"{what}을(를) 입력해 주세요")
    s = " ".join(s.split())
    if not lo <= len(s) <= hi:
        raise ApiError(400, f"{what}은(는) {lo}~{hi}자로 입력해 주세요")
    if any(p.search(s) for p in PII_PATTERNS):
        raise ApiError(422, "개인정보(전화번호, 이메일 등)는 쓸 수 없어요")
    return s


def clean_ip(ip):
    if not isinstance(ip, str) or not IP_RE.match(ip):
        raise ApiError(400, "닉네임 정보가 올바르지 않아요")
    return ip


def post_json(r, extra=None):
    d = {"id": r["id"], "head": r["head"], "title": r["title"], "body": r["body"], "author_ip": r["author_ip"],
         "views": r["views"], "up": r["up"], "down": r["down"], "created_at": r["created_at"]}
    if extra:
        d.update(extra)
    return d


def list_posts(page):
    with db.connect() as con:
        total = con.execute("SELECT COUNT(*) FROM posts WHERE status='ready'").fetchone()[0]
        rows = con.execute(
            "SELECT p.*, (SELECT COUNT(*) FROM comments c WHERE c.post_id=p.id) AS n, "
            "(SELECT MAX(created_at) FROM comments c WHERE c.post_id=p.id) AS last_at "
            "FROM posts p WHERE status='ready' ORDER BY id DESC LIMIT ? OFFSET ?",
            (PAGE_SIZE, (page - 1) * PAGE_SIZE)).fetchall()
    return {"posts": [post_json(r, {"comments": r["n"], "last_comment_at": r["last_at"]}) for r in rows],
            "total": total, "page": page, "page_size": PAGE_SIZE}


def get_post(pid, count_view=True):
    with db.connect() as con:
        if count_view:
            con.execute("UPDATE posts SET views=views+1 WHERE id=? AND status='ready'", (pid,))
        post, _ = board.load(con, pid)
        comments = [board.public_comment(dict(c), post)
                    for c in con.execute("SELECT * FROM comments WHERE post_id=? ORDER BY id", (pid,))]
    return {"post": post_json(post), "comments": comments, "busy": board.is_busy(pid),
            "closed": len(comments) >= board.MAX_COMMENTS}


def create_post(body):
    topic = clean_text(body.get("topic"), 2, 60, "주제")
    ip = clean_ip(body.get("ip"))
    res = agent.write_post(topic)
    if res.get("refused"):
        raise ApiError(422, "이 글은 갤 규칙에 맞지 않아요: " + res["reason"])
    post = dict(res, author_ip=ip)
    personas = board.make_personas(post, ip)
    with db.connect() as con:
        pid = db.insert_post(con, post, personas)
    return {"id": pid}


def vote(table, oid, body):
    d = body.get("dir")
    if d not in ("up", "down"):
        raise ApiError(400, "추천 또는 비추를 골라 주세요")
    with db.connect() as con:
        cur = con.execute(f"UPDATE {table} SET {d}={d}+1 WHERE id=?", (oid,))
        if not cur.rowcount:
            raise ApiError(404, "대상을 찾을 수 없어요")
        r = con.execute(f"SELECT up, down FROM {table} WHERE id=?", (oid,)).fetchone()
    return {"up": r["up"], "down": r["down"]}


def add_comment(pid, body):
    content = clean_text(body.get("content"), 1, MAX_USER_COMMENT, "댓글")
    ip = clean_ip(body.get("ip"))
    parent = body.get("parent_id")
    with db.connect() as con:
        post, _ = board.load(con, pid)
        n = con.execute("SELECT COUNT(*) FROM comments WHERE post_id=?", (pid,)).fetchone()[0]
        if n >= board.MAX_COMMENTS:
            raise ApiError(409, "댓글이 너무 많아 더 쓸 수 없어요")
        if parent is not None:
            ok = isinstance(parent, int) and con.execute("SELECT 1 FROM comments WHERE id=? AND post_id=?",
                                                         (parent, pid)).fetchone()
            if not ok:
                raise ApiError(400, "답글 대상 댓글이 없어요")
        cid = db.insert_comment(con, pid, parent, "user", None, ip, content)
        row = dict(con.execute("SELECT * FROM comments WHERE id=?", (cid,)).fetchone())
    return board.public_comment(row, post)


# ---------- HTTP ----------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "KibaeGall/5.0"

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
        if not self._raw:
            return {}
        try:
            body = json.loads(self._raw)
        except json.JSONDecodeError:
            raise ApiError(400, "JSON 형식이 올바르지 않아요")
        if not isinstance(body, dict):
            raise ApiError(400, "JSON 객체가 필요해요")
        return body

    def handle_any(self, method):
        url = urlparse(self.path)
        path = url.path
        # 본문은 항상 먼저 읽어 둔다(읽지 않으면 keep-alive 연결의 다음 요청이 깨진다)
        n = int(self.headers.get("Content-Length") or 0)
        self._raw = self.rfile.read(n) if 0 < n <= 20000 else b""
        if n > 20000:
            self.close_connection = True
            return self.send_json(413, {"error": "요청이 너무 커요"})
        try:
            if path.startswith("/api/"):
                self.route(method, path[4:], parse_qs(url.query))
            elif method == "GET":
                self.serve_static(path)
            else:
                raise ApiError(404, "not found")
        except (ApiError, board.BoardError) as e:
            self.send_json(e.status, {"error": e.message})
        except AcpError as e:
            self.send_json(502, {"error": f"에이전트 오류예요. kiro-cli 설치와 로그인을 확인해 주세요. ({e})"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa
            self.send_json(500, {"error": "서버 오류가 발생했어요", "detail": type(e).__name__})

    def route(self, method, path, q):
        if path == "/posts" and method == "GET":
            page = int((q.get("page") or ["1"])[0] or 1)
            return self.send_json(200, list_posts(max(1, page)))
        if path == "/posts" and method == "POST":
            return self.send_json(200, create_post(self.read_body()))
        mm = re.fullmatch(r"/posts/(\d+)(?:/(vote|comments|round))?", path)
        if mm:
            pid, sub = int(mm.group(1)), mm.group(2)
            if sub is None and method == "GET":
                return self.send_json(200, get_post(pid, (q.get("view") or ["1"])[0] != "0"))
            if sub == "vote" and method == "POST":
                return self.send_json(200, vote("posts", pid, self.read_body()))
            if sub == "comments" and method == "POST":
                return self.send_json(200, add_comment(pid, self.read_body()))
            if sub == "round" and method == "POST":
                return self.round_stream(pid, self.read_body())
        mm = re.fullmatch(r"/comments/(\d+)/vote", path)
        if mm and method == "POST":
            return self.send_json(200, vote("comments", int(mm.group(1)), self.read_body()))
        raise ApiError(404, "not found")

    def round_stream(self, pid, body):
        kind = body.get("kind")
        targets = [t for t in (body.get("targets") or []) if isinstance(t, int)]
        if kind not in board.ROUND_SIZE:
            raise ApiError(400, "알 수 없는 라운드예요")
        if board.is_busy(pid):
            raise ApiError(409, "키배가 진행 중이에요")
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
                pass   # 사용자가 나가도 라운드는 끝까지 진행해 저장한다

        try:
            saved = board.run_round(pid, kind, targets, emit)
            emit("done", {"count": len(saved)})
        except board.BoardError as e:
            emit("error", {"error": e.message, "status": e.status})
        except Exception as e:  # noqa
            emit("error", {"error": f"서버 오류가 발생했어요 ({type(e).__name__})"})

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


def main():
    db.init()
    seeded = db.load_seed()
    if seeded:
        print(f"시드 게시글 {seeded}개를 등록했어요")
    print(f"에이전트: {agent.AGENT_CMD}  (kiro-cli 설치와 로그인이 필요해요)")
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    print(f"http://localhost:{PORT}/ 에서 실행 중 (종료: Ctrl+C)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
