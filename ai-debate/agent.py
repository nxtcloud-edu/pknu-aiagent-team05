"""토론 서비스용 에이전트 작업: 쟁점 매칭, 안전 검토 + 토론 생성."""
import json
import os
import re

from acp_client import AcpClient, AcpError

MOCK = os.environ.get("AGENT_MODE", "").lower() == "mock"
_client = None


def _ask(prompt):
    global _client
    if _client is None:
        _client = AcpClient()
    return _client.ask(prompt)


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
            return extract_json(_ask(prompt))
        except AcpError as e:
            last = e
    raise last


# ---------- 쟁점 매칭 ----------
def _tokens(s):
    return set(re.findall(r"[0-9a-zA-Z가-힣]{2,}", s.lower()))


def match_thread(topic, threads):
    """threads: [{id, title, a_label, b_label}]. 같은 쟁점의 id 또는 None."""
    if not threads:
        return None
    if MOCK:
        t = _tokens(topic)
        best = max(threads, key=lambda x: len(t & _tokens(x["title"])) / (len(t | _tokens(x["title"])) or 1))
        score = len(t & _tokens(best["title"])) / (len(t | _tokens(best["title"])) or 1)
        return best["id"] if score >= 0.6 else None
    listing = "\n".join(f'{x["id"]}: {x["title"]} (A={x["a_label"]} / B={x["b_label"]})' for x in threads)
    prompt = (
        "너는 토론 주제 분류기다. 도구는 사용하지 말고 아래 정보만으로 판단해라.\n"
        "사용자가 입력한 주제가 기존 스레드 중 '쟁점이 같은 것'이 있는지 찾아라.\n"
        "표현이나 찬반 방향 순서가 달라도 같은 쟁점이면 일치다. "
        "관련은 있지만 쟁점이 다르면(예: '출석 의무화'와 '전자출결 도입') 일치가 아니다.\n"
        f"[기존 스레드]\n{listing}\n\n[입력 주제]\n{topic}\n\n"
        '오직 JSON 한 개로만 답해라: {"match_id": <일치하는 id 정수 또는 null>}'
    )
    data = _ask_json(prompt)
    mid = data.get("match_id")
    return mid if any(x["id"] == mid for x in threads) else None


# ---------- 토론 생성 ----------
KEYS = ["a_claim", "b_claim", "a_rebuttal", "b_rebuttal"]


def generate_debate(topic, progress=lambda m: None):
    """반환: {refused, reason} 또는 {title, a_label, b_label, parts:{key:{text,source,is_fact}}}"""
    if MOCK:
        progress("(모의 에이전트) 토론 생성 중")
        a, b = "찬성", "반대"
        parts = {
            "a_claim": f"'{topic}'에 찬성하는 쪽은 기대되는 이익이 비용보다 크다고 봅니다. 이 입장은 장기적으로 사회적 편익이 커진다는 점을 근거로 듭니다.",
            "b_claim": f"'{topic}'에 반대하는 쪽은 예상하지 못한 부작용과 비용을 우려합니다. 충분한 검증 없이 도입하면 되돌리기 어렵다고 주장합니다.",
            "a_rebuttal": "반대 측이 말한 부작용은 제도 설계로 줄일 수 있습니다. 단계적 시행과 평가를 병행하면 위험은 관리 가능합니다.",
            "b_rebuttal": "찬성 측의 편익은 가정에 기대고 있습니다. 실제 효과가 입증되기 전까지는 신중해야 합니다.",
        }
        return {"title": topic.strip()[:60], "a_label": a, "b_label": b,
                "parts": {k: {"text": v, "source": None, "is_fact": False} for k, v in parts.items()}}
    progress("에이전트가 근거를 검색하고 토론을 작성하는 중")
    prompt = (
        "너는 공정한 토론 진행자다. 아래 주제로 찬반 토론문을 작성해라. 웹 검색과 웹 읽기 도구만 쓸 수 있다.\n"
        "먼저 안전 검토: 혐오 표현, 실존 개인에 대한 비방, 개인정보(이름·연락처 등)가 담긴 주제이거나 "
        "찬반이 성립하지 않는 주제면 거절해라.\n"
        "작성 규칙:\n"
        "- A와 B는 서로 반대 입장이다. 라벨은 짧게(예: '찬성', '반대' 또는 구체적 입장).\n"
        "- 4개 발언(a_claim, b_claim, a_rebuttal, b_rebuttal)을 각 2~3문장, 비슷한 분량으로 쓴다. "
        "rebuttal은 상대 주장에 대한 반박이다.\n"
        "- 양측을 같은 수준의 설득력으로 쓴다. 결론이나 판정은 내리지 않는다.\n"
        "- 통계·사실 주장은 확인한 출처 URL을 source에 넣고 is_fact를 true로 한다. 출처를 확인하지 못했으면 "
        "source는 null, is_fact는 false(의견)로 표시한다.\n"
        "- title은 중립적인 한 문장 쟁점(60자 이내).\n"
        f"\n[주제]\n{topic}\n\n"
        "오직 JSON 한 개로만 답해라.\n"
        '거절: {"refused": true, "reason": "사유"}\n'
        '허용: {"refused": false, "title": "...", "a_label": "...", "b_label": "...", '
        '"a_claim": {"text": "...", "source": "URL 또는 null", "is_fact": true/false}, '
        '"b_claim": {...}, "a_rebuttal": {...}, "b_rebuttal": {...}}'
    )
    data = _ask_json(prompt)
    if data.get("refused"):
        return {"refused": True, "reason": str(data.get("reason") or "생성할 수 없는 주제입니다.")}
    parts = {}
    for k in KEYS:
        p = data.get(k)
        if isinstance(p, str):
            p = {"text": p}
        if not isinstance(p, dict) or not str(p.get("text", "")).strip():
            raise AcpError(f"토론 항목 누락: {k}")
        src = p.get("source")
        src = src.strip() if isinstance(src, str) and re.match(r"^https?://", src.strip()) else None
        # 출처가 없는 사실 주장은 의견으로 표시
        parts[k] = {"text": str(p["text"]).strip(), "source": src, "is_fact": bool(p.get("is_fact")) and bool(src)}
    title = str(data.get("title") or topic).strip()[:100]
    a_label = str(data.get("a_label") or "찬성").strip()[:30]
    b_label = str(data.get("b_label") or "반대").strip()[:30]
    return {"refused": False, "title": title, "a_label": a_label, "b_label": b_label, "parts": parts}
