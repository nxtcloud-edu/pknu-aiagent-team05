# 두근두근 양궁장 (3-Tier)

동물의 숲 느낌의 1인칭 양궁 게임. 3발 합산 30점 만점, 바람 변수, 화살 추적 카메라, 과녁 클로즈업과 NPC 도발.
15초 동안 입력이 없으면 자동 시연이 돌아갑니다.

| 티어 | 역할 | 포트 | 위치 |
|---|---|---|---|
| Web | 정적 파일(Three.js 클라이언트) + /api 프록시 | 8080 | web/ |
| App | 바람 생성, 점수 계산, 대사 선택 REST API | 3000 | app/ |
| DB | SQLite 기반 데이터 서비스 (플레이어, 점수, 도발 대사) | 4000 | db/ |

브라우저 -> Web -> App -> DB 순서로만 통신합니다.

## 실행 (Node.js 22.5 이상)
```powershell
cd archery-game
cd web; npm install; cd ..   # 최초 1회
.\start.ps1                  # 3개 서버 실행 후 브라우저 열기
```
종료: 포트 3000, 4000, 8080을 쓰는 node 프로세스를 종료

## 점검 도구 (선택)
`tools/`에서 `npm install` 후 사용. 설치된 Edge를 헤드리스로 띄웁니다.
- `node shot.mjs <출력폴더> [--demo]`: 화면별 스크린샷
- `node trace.mjs`: 비행 중 카메라 추적 거리 측정
- `node clean-test-data.mjs`: 점검용 닉네임(shot1234, tr1234) 기록 삭제
