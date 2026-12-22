"""최소 ACP(Agent Client Protocol) 클라이언트. `kiro-cli acp`와 stdio(JSON-RPC, 줄 단위)로 통신한다.

- 프롬프트마다 새 세션을 만들어 대화가 섞이지 않게 한다.
- 권한 요청은 검색/웹 읽기/사고(think)만 허용하고 나머지(파일 수정, 명령 실행 등)는 거절한다.
"""
import json
import os
import queue
import shlex
import shutil
import subprocess
import threading

ALLOWED_TOOL_KINDS = {"search", "fetch", "think"}


class AcpError(Exception):
    pass


class AcpClient:
    def __init__(self, command=None, cwd=None, timeout=180):
        self.command = command or os.environ.get("AGENT_CMD", "kiro-cli acp")
        self.cwd = cwd or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "agent_cwd")
        self.timeout = timeout
        self._proc = None
        self._inbox = queue.Queue()
        self._next_id = 0
        self._lock = threading.Lock()  # 에이전트 호출은 한 번에 하나씩

    # ---- 프로세스 관리 ----
    def _start(self):
        if self._proc and self._proc.poll() is None:
            return
        os.makedirs(self.cwd, exist_ok=True)
        argv = shlex.split(self.command, posix=False)
        argv = [a.strip('"') for a in argv]
        exe = shutil.which(argv[0])
        if not exe:
            raise AcpError(f"에이전트 실행 파일을 찾을 수 없습니다: {argv[0]}")
        argv[0] = exe
        self._inbox = queue.Queue()
        self._proc = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=self.cwd, text=True, encoding="utf-8", bufsize=1,
        )
        threading.Thread(target=self._reader, args=(self._proc,), daemon=True).start()
        self._request("initialize", {
            "protocolVersion": 1,
            "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
        })

    def _reader(self, proc):
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                self._inbox.put(json.loads(line))
            except json.JSONDecodeError:
                continue
        self._inbox.put(None)  # EOF

    def close(self):
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    # ---- JSON-RPC ----
    def _send(self, obj):
        self._proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()

    def _request(self, method, params, on_chunk=None):
        self._next_id += 1
        rid = self._next_id
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        while True:
            try:
                msg = self._inbox.get(timeout=self.timeout)
            except queue.Empty:
                self.close()
                raise AcpError("에이전트 응답 시간 초과")
            if msg is None:
                raise AcpError("에이전트 프로세스가 종료되었습니다")
            if "method" in msg:
                self._handle_incoming(msg, on_chunk)
            elif msg.get("id") == rid:
                if "error" in msg:
                    raise AcpError(str(msg["error"]))
                return msg.get("result")

    def _handle_incoming(self, msg, on_chunk):
        method = msg["method"]
        params = msg.get("params") or {}
        if method == "session/update":
            upd = params.get("update", {})
            if upd.get("sessionUpdate") == "agent_message_chunk":
                content = upd.get("content", {})
                if content.get("type") == "text" and on_chunk:
                    on_chunk(content.get("text", ""))
            return
        if "id" not in msg:
            return  # 그 외 알림은 무시
        if method == "session/request_permission":
            kind = (params.get("toolCall") or {}).get("kind")
            options = params.get("options") or []
            want = "allow" if kind in ALLOWED_TOOL_KINDS else "reject"
            pick = next((o for o in options if o.get("kind", "").startswith(want)), None)
            if pick:
                outcome = {"outcome": "selected", "optionId": pick["optionId"]}
            else:
                outcome = {"outcome": "cancelled"}
            self._send({"jsonrpc": "2.0", "id": msg["id"], "result": {"outcome": outcome}})
        else:  # fs/*, terminal/* 등은 지원하지 않는다
            self._send({"jsonrpc": "2.0", "id": msg["id"],
                        "error": {"code": -32601, "message": "not supported"}})

    # ---- 공개 API ----
    def ask(self, prompt):
        """프롬프트를 보내고 에이전트의 전체 텍스트 응답을 돌려준다."""
        with self._lock:
            self._start()
            try:
                res = self._request("session/new", {"cwd": self.cwd, "mcpServers": []})
                sid = res["sessionId"]
                chunks = []
                self._request("session/prompt", {
                    "sessionId": sid,
                    "prompt": [{"type": "text", "text": prompt}],
                }, on_chunk=chunks.append)
                return "".join(chunks)
            except (BrokenPipeError, OSError) as e:
                self.close()
                raise AcpError(f"에이전트 통신 오류: {e}")


if __name__ == "__main__":  # 개발 순서 1단계: 연결 확인
    print(AcpClient().ask("한 문장으로 인사해줘."))
