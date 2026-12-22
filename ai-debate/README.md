# AI 찬반 토론 서비스 (ACP)

`ACP_개발명세.md` 구현. Python 3.10+ 표준 라이브러리만 사용합니다(추가 설치 없음).

## 실행
```
cd ACP
python server.py                 # kiro-cli acp 사용 (kiro-cli 로그인 필요)
$env:AGENT_MODE="mock"; python server.py   # 에이전트 없이 모의 토론으로 시연
python test_smoke.py             # 모의 에이전트로 전체 흐름 테스트
```
브라우저: http://localhost:8000/

## 구성
| 파일 | 역할 |
|---|---|
| `acp_client.py` | ACP stdio 클라이언트 (검색·웹 읽기만 허용, 나머지 권한 거절) |
| `agent.py` | 쟁점 매칭, 안전 검토 + 토론 생성 프롬프트 |
| `db.py` | SQLite 스키마 (threads, debates, votes) |
| `server.py` | API, SSE 생성 진행 상태, 중복 방지, 운영자 API |
| `static/index.html` | 모바일 우선 웹 화면 |
| `docs/index.html` | 설명 HTML (S3 정적 배포용, 서비스 버튼 링크를 배포 주소로 교체) |

## API (`/api` 접두사)
`GET /threads`, `POST /threads/match`, `POST /threads`(SSE: status/done/error), `GET /threads/{id}`,
`POST|PATCH /threads/{id}/vote`, `POST /threads/{id}/skip`, `GET /threads/{id}/result`.
운영자(`X-Admin-Token`): `GET /admin/threads`, `POST /admin/threads/{id}/hide|unhide`, `GET /admin/threads/{id}/analytics`.

## 환경 변수
`PORT`(8000), `AGENT_CMD`(kiro-cli acp), `AGENT_MODE=mock`, `DB_PATH`, `ADMIN_TOKEN`(없으면 운영자 API 비활성), `HMAC_SECRET`,
`IP_VOTE_LIMIT`(50), `RATE_PER_MIN`(300), `WRITE_PER_MIN`(60), `CREATE_PER_HOUR`(5), `MAX_WAITING`(3),
`TRUST_PROXY=1`(프록시 뒤에서 X-Forwarded-For 사용), `COOKIE_SECURE=1`(HTTPS).

## 범위 메모
- P0, P1 구현. P2(약점 저격, 항소, 상세 리포트)는 미구현.
- 설명 HTML의 S3 배포와 공개 서비스에서 개인 계정 에이전트 사용 가능 여부 확인은 직접 해야 합니다.
