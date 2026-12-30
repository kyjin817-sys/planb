# 플랜B: 제출 16분 전, 노션이 안 열립니다

2026년 10월 23일 낮 12시 38분, 노션이 실제로 16분 동안 멈췄다. 그 시간을 1분으로 줄여 겪어 보는 훈련이다. 조별과제 제출 전날 밤, 자료를 노션에만 둔 조원이 연다.

**바로 해 보기: https://kyjin817-sys.github.io/planb/**

GenRank.com 개발·영상 공모전 2027 개발 트랙 출품작.

1. [훈련 시작]을 누르면 연습용 문서가 멈추고 노션의 실제 공지가 당시 시각대로 도착한다.
2. 내 기기에서 발표 자료 사본을 진짜로 찾아 연다. 파일 이름과 저장한 날짜만 브라우저 안에서 읽고 보내지 않는다.
3. AI가 노션과 함께 꺼낸 문서 도구 중 옮겨 쓸 곳을 정한다.
4. 못 한 일이 오늘 밤 할 일로 남고, 조원에게 훈련을 보내거나 제출 하루 전 알림을 달력에 넣는다.

훈련은 세 가지다. 옮겨 갈 후보는 GenRank.com 답변에서 함께 나온 도구이고, 고르면 그 도구가 같은 시간에 장애를 공지했는지 알려 준다.

| 훈련 | 실제 장애 (한국 시간) | AI가 함께 말한 도구의 그때 |
|---|---|---|
| [노션](https://kyjin817-sys.github.io/planb/) | 2026-10-23 12:38, 16분 | Confluence는 공지된 장애 없음 |
| [Claude Code](https://kyjin817-sys.github.io/planb/drill/claude-code/) | 2026-10-24 08:37, 16분 | **Cursor도 08:39에 장애 공지.** 고르면 막힌다 |
| [Claude](https://kyjin817-sys.github.io/planb/drill/claude/) | 2026-12-07 16:30, 51분 | ChatGPT, Perplexity는 공지된 장애 없음 |

공지 시간이 겹쳐도 바로 "멈췄다"고 하지 않는다. 공지를 읽고 확인한 것만 `config/drills.json`의 `down`에 적는다. GitHub 장애와 겹친 Jira·Notion 공지는 메일 연동 같은 작은 문제여서 뺐다.

**찾은 사실**: 노션이 나온 AI 답변 126개(측정 주 2026-12-06~12-27) 중 노션이 멈출 수 있다고 알려 준 답은 0개, 백업이나 내보내기를 확인하라고 한 답은 2개다. 관련 낱말로 찾은 문장을 읽고 셌다. 답변 수가 바뀌면 `planb/drill.py`가 멈추고 다시 읽으라고 알린다.

## 쓴 GenRank.com API

| 경로 | 쓰는 곳 | 화면 |
|---|---|---|
| `GET /api/v2/categories/{key}/questions` | `planb/genrank.py` | 물은 질문 목록 |
| `GET /api/v2/questions/results` | `planb/genrank.py` | 함께 추천된 도구 (Claude Code·Claude 훈련의 옮겨 갈 후보, 도구별 장애 기록) |
| `GET /api/v2/questions/{slug}/results?week=` | 4주치 수집 | 126개 중 0개, 옮겨 쓸 문서 도구 |

키는 환경 변수 `GENRANK_API_KEY`로만 읽고 화면과 저장소에 두지 않는다. 받은 응답은 저장해 두고 화면은 집계만 쓴다.

## 실행

```bash
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/python -m pytest -q
.venv/bin/python -m planb.collect          # 공식 상태 페이지 24곳, 키 필요 없음
GENRANK_API_KEY=... .venv/bin/python -m planb.genrank
.venv/bin/python -m planb.report notion github
```

추천 집계와 화면:

```bash
.venv/bin/python -m planb.recommend        # GenRank 원문에서 공개용 집계만 추출
.venv/bin/python -m planb.drill            # 노션 훈련에 쓸 4주치 집계
.venv/bin/python -m planb.build            # dist/에 정적 사이트 생성
python3 -m http.server -d dist
```

## 상태 판정

| 상태 | 뜻 |
|---|---|
| `incident` | 그 시간에 공지된 장애와 겹침 |
| `no_notice` | 관찰 기간 안이지만 공지된 장애 없음. **정상이었다는 뜻이 아님** |
| `outside_window` | 관찰 기간이 그 시간을 전부 덮지 못함 |
| `unavailable` | 이력이 없거나, 가까운 공지의 정확한 시각을 알 수 없음 |

장애 시간이 겹쳐도 원인이 같다고 보지 않으며, 미래 장애를 예측하지 않는다.

## 데이터

- 장애: 각 회사의 공식 상태 페이지. 회사가 직접 공지한 것만 포함한다.
- 장애 이력은 `history/status.json`에 쌓이며 GitHub Actions가 6시간마다 갱신하고 사이트를 다시 배포한다.
- 한 상태 페이지를 여러 제품이 쓰면(GitHub, Claude, Cursor) 공지에 적힌 구성요소로 나눈다. 구성요소가 없는 공지는 판단을 보류한다.
- 추천 집계(`history/recommend.json`)는 GitHub Actions가 화·목요일에 새 측정 주를 확인해 갱신한다. 답변이 크게 줄었으면 지난 집계를 그대로 둔다. 훈련 화면의 126개는 문장을 하나씩 읽고 센 값이라 측정 주를 고정했다.
- 추천: 출처 [GenRank.com](https://www.genrank.com/ko-kr). 원문은 `data/`에만 두고 저장소에 올리지 않는다.
- 나중에 등록된 공지는 `display_at`으로 실제 시각을 복원하고, 복원할 수 없으면 판단을 보류한다.

## 만든 과정

AI 코딩 도구 Claude Code로 주제 후보 조사와 제안, 코드, 테스트, 화면 설계와 문구, AI 답변 문장 판정(126개 중 0개, 2개), 시연 영상 녹화를 했다. 주제 결정과 방향, 공개와 제출 결정은 사람이 했다.

글꼴: Do Hyeon, Gothic A1 (Google Fonts, SIL Open Font License 1.1).
