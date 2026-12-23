"""에이전트(Kiro CLI, ACP) 연결과 글쓰기(안전 검토 + 디시 스타일 제목·본문 생성)."""
import json
import os
import re
import shlex

from acp_client import AcpClient, AcpError

# 에이전트는 Kiro CLI(ACP) 하나만 쓴다. 명령은 AGENT_CMD로만 바꿀 수 있다.
AGENT_CMD = os.environ.get("AGENT_CMD", "kiro-cli acp")
_client = None


def client():
    global _client
    if _client is None:
        _client = AcpClient(shlex.split(AGENT_CMD, posix=False))
    return _client


def ask(prompt):
    """새 세션에서 프롬프트 하나를 보내고 텍스트 응답을 받는다. (테스트에서는 이 함수를 대체한다)"""
    return client().ask(prompt)


def extract_json(text):
    """응답에서 첫 번째 JSON 객체를 꺼낸다."""
    text = re.sub(r"```(?:json)?", "", text)
    start = text.find("{")
    while start != -1:
        depth = 0
        in_str = esc = False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
            elif c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except json.JSONDecodeError:
                        break
        start = text.find("{", start + 1)
    raise AcpError("에이전트 응답에서 JSON을 찾지 못했습니다")


def _ask_json(prompt, retries=1):
    last = None
    for _ in range(retries + 1):
        try:
            return extract_json(ask(prompt))
        except AcpError as e:
            last = e
    raise last


HEADS = ("일반", "질문", "논쟁")

WRITE_PROMPT = """너는 익명 커뮤니티 '키배 갤러리'에 글을 올리는 글쓴이 대신 글을 써 주는 역할이다. 도구는 절대 쓰지 말고 바로 답해라.

1) 먼저 주제를 검토한다. 음식 취향, 일상 습관, 사소한 논쟁, 가벼운 고민처럼 가볍게 키배 뜰 수 있는 주제만 허용한다.
정치, 종교, 성별·인종·지역·세대 갈등, 혐오, 실존 인물(연예인·정치인 포함) 비방, 개인정보, 자해·범죄, 심각한 사회 문제는 거절한다.

2) 허용이면 주제를 커뮤니티 글쓴이 말투로 다시 쓴다. 중립적으로 다듬지 말고 진짜 게시판 글처럼 쓴다.
- title: 40자 이내 반말 제목. 단정, 도발, 물음, 하소연 중 하나의 톤. 예) "솔직히 피자가 치킨 이기는 건 불가능 아님?", "알람 5분 간격으로 10개 맞추는 거 정상임?"
- body: 2~4줄, 120자 이내. 음슴체·반말로 글쓴이가 이 글을 쓴 상황과 자기 입장을 쓰고, 떡밥을 던진다. 줄은 \\n으로 나눈다.
- 제목과 본문의 톤과 끝맺음을 매번 다르게 한다. "~아님?" 제목과 "반박 ㄱㄱ" 끝맺음만 반복하지 말고, 하소연("~해서 빡침"), 자랑("~함 부럽지?"), 질문("~하는 사람 나만 있음?"), 단정("~가 정답임 ㅇㅇ") 등을 골고루 쓴다.
- 글쓴이 입장은 한쪽으로 살짝 기울인다(키배가 잘 붙게).
- head: 일반, 질문, 논쟁 중 하나. 대놓고 편을 가르면 논쟁, 남들 의견을 묻는 글이면 질문, 하소연·잡담이면 일반.
- op_stance: 글쓴이 입장 한 줄 요약. counter_stance: 정반대 입장 한 줄 요약. third_stance: 둘 다 아닌 제3의 딴소리 입장 한 줄 요약(예: "둘 다 별로고 족발이 진리").
- 욕설, 비속어(초성 욕 포함), 혐오 은어, 외모 비하, 성적 표현은 쓰지 않는다.

[주제]
{topic}

오직 JSON 한 개로만 답해라.
거절: {{"refused": true, "reason": "사유"}}
허용: {{"refused": false, "head": "...", "title": "...", "body": "...", "op_stance": "...", "counter_stance": "...", "third_stance": "..."}}"""


def write_post(topic):
    """반환: {refused, reason} 또는 {head, title, body, op_stance, counter_stance, third_stance}"""
    data = _ask_json(WRITE_PROMPT.format(topic=topic))
    if data.get("refused"):
        return {"refused": True, "reason": str(data.get("reason") or "갤 규칙에 맞지 않는 주제예요")}
    out = {k: str(data.get(k) or "").strip() for k in ("title", "body", "op_stance", "counter_stance", "third_stance")}
    if not out["title"] or not out["body"]:
        raise AcpError("게시글을 만들지 못했어요")
    out["title"] = out["title"][:60]
    out["body"] = "\n".join(l.strip() for l in out["body"].replace("\\n", "\n").split("\n") if l.strip())[:300]
    out["head"] = data.get("head") if data.get("head") in HEADS else "일반"
    out["op_stance"] = out["op_stance"] or "글쓴이 입장"
    out["counter_stance"] = out["counter_stance"] or "글쓴이 반대 입장"
    out["third_stance"] = out["third_stance"] or "둘 다 아니라는 딴소리"
    return out
