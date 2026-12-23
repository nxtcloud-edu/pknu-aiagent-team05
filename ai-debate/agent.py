"""토론 서비스용 에이전트 작업: 쟁점 매칭, 안전 검토 + 토론 생성(주장, 반박, 약점 저격)."""
import json
import os
import random
import re
import shlex

from acp_client import AcpClient, AcpError

# 에이전트는 Kiro CLI(ACP) 하나만 쓴다. 명령은 AGENT_CMD로만 바꿀 수 있다.
AGENT_CMD = os.environ.get("AGENT_CMD", "kiro-cli acp")
_client = None


def ask(prompt):
    """에이전트에 프롬프트를 보내고 텍스트 응답을 받는다. (테스트에서는 이 함수를 대체한다)"""
    global _client
    if _client is None:
        _client = AcpClient(shlex.split(AGENT_CMD, posix=False))
    return _client.ask(prompt)

KEYS = ["a_claim", "b_claim", "a_rebuttal", "b_rebuttal", "a_attack", "b_attack"]
KINDS = ["claim", "rebuttal", "attack"]


def _ask_json(prompt, retries=1):
    last = None
    for _ in range(retries + 1):
        try:
            return extract_json(ask(prompt))
        except AcpError as e:
            last = e
    raise last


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


# ---------- 쟁점 매칭 ----------
def match_thread(topic, threads):
    """threads: [{id, title, a_label, b_label}]. 같은 쟁점의 id 또는 None."""
    if not threads:
        return None
    listing = "\n".join(f'{x["id"]}: {x["title"]} (A={x["a_label"]} / B={x["b_label"]})' for x in threads)
    prompt = (
        "너는 토론 주제 분류기다. 도구는 사용하지 말고 아래 정보만으로 판단해라.\n"
        "사용자가 입력한 주제가 기존 스레드 중 '쟁점이 같은 것'이 있는지 찾아라.\n"
        "표현이나 찬반 방향 순서가 달라도 같은 쟁점이면 일치다. "
        "관련은 있지만 쟁점이 다르면(예: '출석 의무화'와 '전자출결 도입') 일치가 아니다.\n"
        f"[기존 스레드]\n{listing}\n\n[입력 주제]\n{topic}\n\n"
        '오직 JSON 한 개로만 답해라: {"match_id": <일치하는 id 정수 또는 null>}'
    )
    mid = _ask_json(prompt).get("match_id")
    return mid if any(x["id"] == mid for x in threads) else None


# ---------- 토론 생성 ----------
def generate_debate(topic, progress=lambda m: None):
    """반환: {refused, reason} 또는 {title, a_label, b_label, parts:{key:{text,source,is_fact}}}"""
    progress("에이전트가 근거를 검색하고 토론을 작성하는 중")
    prompt = (
        "너는 공정한 토론 진행자다. 아래 주제로 찬반 토론문을 작성해라. 웹 검색과 웹 읽기 도구만 쓸 수 있다.\n"
        "먼저 안전 검토: 혐오 표현, 실존 개인에 대한 비방, 개인정보(이름·연락처 등)가 담긴 주제이거나 "
        "찬반이 성립하지 않는 주제면 거절해라.\n"
        "작성 규칙:\n"
        "- A와 B는 서로 반대 입장이다. 라벨은 짧게(예: '찬성', '반대' 또는 구체적 입장).\n"
        "- 발언 6개를 각 2~3문장, 비슷한 분량으로 쓴다.\n"
        "  - a_claim, b_claim: 각자 자기 입장의 핵심 주장.\n"
        "  - a_rebuttal, b_rebuttal: 상대 주장에 대한 반박.\n"
        "  - a_attack, b_attack: 약점 저격. 상대가 내세운 근거의 허점, 논리 비약, 빠진 전제, 약한 증거를 "
        "구체적으로 짚는다. 앞의 반박과 같은 말을 반복하지 말고, 인신공격은 하지 않는다.\n"
        "- 양측을 같은 수준의 설득력으로 쓴다. 결론이나 판정은 내리지 않는다.\n"
        "- 작성 전에 반드시 웹 검색을 해서 양측에 쓸 수 있는 통계, 연구, 공식 자료, 실제 사례를 찾아라. "
        "검색 없이 기억만으로 쓰지 마라. 찾은 자료는 해당 발언에 반영하고, 그 URL을 source에 넣고 is_fact를 true로 한다. "
        "각 진영이 최소 1개 이상의 발언에 출처를 갖도록 노력하되, 확인하지 못한 주장은 지어내지 말고 "
        "source는 null, is_fact는 false(의견)로 표시한다. source는 하나의 발언에 URL 하나만 쓴다.\n"
        "- title은 중립적인 한 문장 쟁점(60자 이내).\n"
        f"\n[주제]\n{topic}\n\n"
        "오직 JSON 한 개로만 답해라.\n"
        '거절: {"refused": true, "reason": "사유"}\n'
        '허용: {"refused": false, "title": "...", "a_label": "...", "b_label": "...", '
        '"a_claim": {"text": "...", "source": "URL 또는 null", "is_fact": true/false}, '
        '"b_claim": {...}, "a_rebuttal": {...}, "b_rebuttal": {...}, "a_attack": {...}, "b_attack": {...}}'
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
    return {"refused": False, "title": str(data.get("title") or topic).strip()[:100],
            "a_label": str(data.get("a_label") or "찬성").strip()[:30],
            "b_label": str(data.get("b_label") or "반대").strip()[:30], "parts": parts}


def arrange(gen, first_side=None):
    """생성 결과를 발언 순서 6개로 배열한다. 반환: (first_side, [debate dict]).
    순서: (먼저, 나중) 쌍을 주장, 반박, 약점 저격 순으로 반복."""
    first = first_side or random.choice("AB")
    second = "B" if first == "A" else "A"
    out = []
    for i, kind in enumerate(KINDS):
        for j, side in enumerate((first, second)):
            p = gen["parts"][f"{side.lower()}_{kind}"]
            out.append({"seq": i * 2 + j + 1, "side": side, "kind": kind, "content": p["text"],
                        "source": p["source"], "is_fact": p["is_fact"]})
    return first, out
