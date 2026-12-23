# AI 찬반 토론 서비스 (ai-debate)

AI의 양측 변론(주장, 반박, 약점 저격)을 듣고도 내 생각이 그대로인지 확인하는 서비스. **로컬 실행용**입니다.
Python 3.10+ 표준 라이브러리만 사용합니다(추가 설치 없음).

## 실행
```
cd ai-debate
python server.py        # http://localhost:8000/
python test_smoke.py    # 가짜 에이전트로 전체 흐름 테스트 (에이전트 불필요)
```
휴대폰 등 다른 기기에서 보려면 `HOST=0.0.0.0` 환경 변수를 설정합니다.

첫 실행 때 `seed/threads.json`의 샘플 스레드가 자동 등록됩니다. 에이전트 없이도 샘플을 보고 투표할 수 있습니다.

## 에이전트 (Kiro CLI)
- 새 주제 생성과 같은 쟁점 확인은 `kiro-cli acp`(ACP)로 처리합니다. **kiro-cli 설치와 로그인이 필요**합니다. 없으면 새 주제 생성만 실패하고 샘플 열람과 투표는 됩니다.
- 권한은 웹 검색과 웹 읽기만 허용하고 파일 수정, 명령 실행은 거절합니다.
- 서버를 켠 계정의 사용량(크레딧)이 새 주제 생성마다 소모됩니다.
- 실행 명령을 바꾸려면 `AGENT_CMD`(기본 `kiro-cli acp`)를 설정합니다.

## 구성
| 파일 | 역할 |
|---|---|
| `acp_client.py` | ACP stdio 클라이언트 (권한 처리) |
| `agent.py` | 쟁점 매칭, 안전 검토 + 6발언 토론 생성 프롬프트 |
| `db.py` | SQLite 스키마와 샘플 등록 (스키마가 ver1이면 개발용 DB를 자동 초기화) |
| `server.py` | API와 정적 파일 서버 |
| `static/index.html` | 모바일 우선 웹 화면 |
| `seed/threads.json` | 샘플 스레드 |
| `seed_tool.py` | 샘플 만들기 (`generate "주제"...`, `export`) |
| `docs/index.html` | 설명 HTML (S3 정적 배포용) |

## API (`/api` 접두사)
`GET /threads`, `POST /threads/match`, `POST /threads`(SSE: status/done/error), `GET /threads/{id}`,
`POST /threads/{id}/vote`, `PATCH /votes/{vote_id}`, `GET /threads/{id}/result`.

## 동작 규칙
- 중복 투표는 막지 않습니다. 스레드에 들어가면 항상 투표 화면부터 시작하고, 아래 작은 "결과 보기"로 투표 없이 결과를 볼 수 있습니다(기록 없음).
- 통계는 최초·재선택을 모두 마친 투표만 집계하며 모든 항목을 공개합니다.
- 결과 화면: 전후 막대 아래 "상세 통계 보기"에서 연령대·성별(응답 안 함 포함) 그룹별 전후 막대를 봅니다. 마음을 움직인 발언 중 최다 선택 발언(동률이면 모두)은 토론 목록에서 테두리가 빛납니다.
- 새 주제 생성은 한 번에 하나씩 처리합니다(같은 쟁점의 중복 생성 방지).

## 환경 변수
`PORT`(8000), `HOST`(127.0.0.1), `AGENT_CMD`(kiro-cli acp), `DB_PATH`, `SEED_PATH`

## 저장소에 올리지 않는 것
`data/`(DB, 에이전트 작업 폴더), `__pycache__/`
