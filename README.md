# 플랜B

AI가 추천한 도구는, 내 도구가 멈췄던 그 시간에 실제로 대안이 될 수 있었을까?

GenRank.com 개발·영상 공모전 2027 개발 트랙 출품작 (개발 중).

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
- 장애 이력은 `history/status.json`에 쌓이며 GitHub Actions가 6시간마다 갱신한다.
- 한 상태 페이지를 여러 제품이 쓰면(GitHub, Claude, Cursor) 공지에 적힌 구성요소로 나눈다. 구성요소가 없는 공지는 판단을 보류한다.
- 추천: 출처 [GenRank.com](https://www.genrank.com/ko-kr). 원문은 `data/`에만 두고 저장소에 올리지 않는다.
- 나중에 등록된 공지는 `display_at`으로 실제 시각을 복원하고, 복원할 수 없으면 판단을 보류한다.
