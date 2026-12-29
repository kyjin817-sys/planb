"""과거 장애 재현. '기록 없음'을 '정상'으로 해석하지 않는다."""
import json
import time

INCIDENT = "incident"          # 그 시간에 공지된 장애와 겹침
NO_NOTICE = "no_notice"        # 관찰 기간 안, 공지된 장애 없음 (정상이라는 뜻이 아님)
OUTSIDE = "outside_window"     # 관찰 기간이 그 시간을 전부 덮지 못함
UNAVAILABLE = "unavailable"    # 이력이 없거나, 가까운 공지의 정확한 시각을 알 수 없음
OUTAGE = ("minor", "major", "critical", "unknown")
SERIOUS = ("major", "critical")
VAGUE = 86400  # 지속 시간을 모르는 공지의 앞뒤 하루는 판단을 보류한다


def _rows(con, tool, where, args):
    """(이 제품에 해당하는 공지, 어느 제품인지 적히지 않은 공지)."""
    rows = con.execute(f"SELECT * FROM incidents WHERE service=? AND {where} ORDER BY started",
                       (tool["source"], *args)).fetchall()
    want = set(tool.get("components") or [])
    if not want:
        return rows, []
    parts = [(r, set(json.loads(r["components"]))) for r in rows]
    return [r for r, c in parts if c & want], [r for r, c in parts if not c]


def state(con, tool, start, end, now=None):
    now = now or int(time.time())
    q = ",".join("?" * len(OUTAGE))
    hits, unclear = _rows(con, tool, f"impact IN ({q}) AND flags NOT LIKE '%duration_unknown%' "
                          "AND started<? AND COALESCE(ended,?)>?", (*OUTAGE, end, now, start))
    if hits:
        return INCIDENT, hits
    vague, vague_unclear = _rows(con, tool, f"impact IN ({q}) AND flags LIKE '%duration_unknown%' "
                                 "AND started BETWEEN ? AND ?", (*OUTAGE, start - VAGUE, end + VAGUE))
    if unclear or vague or vague_unclear:
        return UNAVAILABLE, unclear + vague + vague_unclear
    cov = con.execute("SELECT start,end FROM coverage WHERE service=?", (tool["source"],)).fetchall()
    if not cov:
        return UNAVAILABLE, []
    if any(c["start"] <= start and c["end"] >= end for c in cov):
        return NO_NOTICE, []
    return OUTSIDE, []


def outages(con, tool, impacts=SERIOUS):
    """재현할 수 있는 장애: 끝났고, 시작과 끝을 믿을 수 있는 것만."""
    q = ",".join("?" * len(impacts))
    rows, _ = _rows(con, tool, f"impact IN ({q}) AND ended>started AND flags NOT LIKE '%over_72h%' "
                    "AND flags NOT LIKE '%end_estimated%'", impacts)
    return rows[::-1]


def excluded(con, tool, impacts=SERIOUS):
    """시작이나 끝이 불분명하거나 72시간 넘게 열려 재현에서 뺀 공지 수 (진행 중 포함)."""
    q = ",".join("?" * len(impacts))
    return len(_rows(con, tool, f"impact IN ({q})", impacts)[0]) - len(outages(con, tool, impacts))


def replay(con, primary, others, impacts=SERIOUS, now=None):
    """주 도구의 장애마다 다른 도구의 당시 상태를 붙인다. 인과관계는 주장하지 않는다."""
    return [(r, {o["id"]: state(con, o, r["started"], r["ended"], now)[0] for o in others})
            for r in outages(con, primary, impacts)]


def summarize(result, other):
    s = [states[other] for _, states in result]
    return {k: s.count(k) for k in (INCIDENT, NO_NOTICE, OUTSIDE, UNAVAILABLE)}
