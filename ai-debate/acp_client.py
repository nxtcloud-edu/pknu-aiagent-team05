"""최소 ACP(Agent Client Protocol) 클라이언트. ACP 에이전트를 stdio(JSON-RPC, 줄 단위)로 다룬다.

- ask(): 새 세션에서 프롬프트 하나를 보내고 전체 응답을 받는다 (주제 생성용).
- new_session() + prompt(): 세션을 유지하며 턴마다 프롬프트를 보낸다 (한 판 진행용). 글자 조각을 실시간으로 전달한다.
- 이 서비스는 도구가 필요 없으므로 에이전트의 모든 도구 권한 요청(검색, 파일, 명령)을 거절한다.
- 에이전트 호출은 한 번에 하나씩 순서대로 처리한다.
"""
import json
import os
import queue
import shutil
import subprocess
import threading


class AcpError(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class AcpClient:
    def __init__(self, command, cwd=None, timeout=120):
        """command: 실행 인자 목록. 예) ["kiro-cli", "acp"]"""
        self.command = list(command)
        self.cwd = cwd or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "agent_cwd")
        self.timeout = timeout
        self.generation = 0  # 에이전트 프로세스가 새로 뜰 때마다 증가 (이전 세션 무효 판단용)
        self._proc = None
        self._inbox = queue.Queue()
        self._next_id = 0
        self._lock = threading.Lock()

    # ---- 프로세스 관리 ----
    def _start(self):
        if self._proc and self._proc.poll() is None:
            return
        os.makedirs(self.cwd, exist_ok=True)
        exe = shutil.which(self.command[0])
        if not exe:
            raise AcpError(f"실행 파일을 찾을 수 없습니다: {self.command[0]} (설치되어 있는지 확인해 주세요)")
        self._inbox = queue.Queue()
        self._proc = subprocess.Popen(
            [exe] + self.command[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=self.cwd, text=True, encoding="utf-8", bufsize=1,
        )
        self.generation += 1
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
                    err = msg["error"] if isinstance(msg["error"], dict) else {}
                    raise AcpError(err.get("message") or str(msg["error"]), err.get("code"))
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
            # 도구는 쓰지 않는다: 모든 권한 요청을 거절한다
            options = params.get("options") or []
            pick = next((o for o in options if o.get("kind", "").startswith("reject")), None)
            outcome = {"outcome": "selected", "optionId": pick["optionId"]} if pick else {"outcome": "cancelled"}
            self._send({"jsonrpc": "2.0", "id": msg["id"], "result": {"outcome": outcome}})
        else:  # fs/*, terminal/* 등은 지원하지 않는다
            self._send({"jsonrpc": "2.0", "id": msg["id"],
                        "error": {"code": -32601, "message": "not supported"}})

    def _new_session_locked(self):
        return self._request("session/new", {"cwd": self.cwd, "mcpServers": []})["sessionId"]

    # ---- 공개 API ----
    def new_session(self):
        """세션을 하나 만든다. 반환: (세션 ID, 에이전트 세대 번호)"""
        with self._lock:
            try:
                self._start()
                return self._new_session_locked(), self.generation
            except (BrokenPipeError, OSError) as e:
                self.close()
                raise AcpError(f"에이전트 통신 오류: {e}")

    def prompt(self, sid, text, on_chunk=None, generation=None):
        """기존 세션에 프롬프트를 보내고 전체 응답을 돌려준다. 조각은 on_chunk로 바로 전달한다."""
        with self._lock:
            try:
                self._start()
                if generation is not None and generation != self.generation:
                    raise AcpError("에이전트가 다시 시작되어 이 세션을 이어갈 수 없어요", -1)
                chunks = []

                def collect(t):
                    chunks.append(t)
                    if on_chunk:
                        on_chunk(t)

                self._request("session/prompt", {"sessionId": sid, "prompt": [{"type": "text", "text": text}]},
                              on_chunk=collect)
                return "".join(chunks)
            except (BrokenPipeError, OSError) as e:
                self.close()
                raise AcpError(f"에이전트 통신 오류: {e}")

    def ask(self, prompt):
        """새 세션에서 프롬프트 하나를 보내고 전체 응답을 돌려준다."""
        with self._lock:
            try:
                self._start()
                sid = self._new_session_locked()
                chunks = []
                self._request("session/prompt", {"sessionId": sid, "prompt": [{"type": "text", "text": prompt}]},
                              on_chunk=chunks.append)
                return "".join(chunks)
            except (BrokenPipeError, OSError) as e:
                self.close()
                raise AcpError(f"에이전트 통신 오류: {e}")
