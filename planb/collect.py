"""공식 상태 페이지의 장애 공지를 수집한다: python3 -m planb.collect"""
import json
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from .store import ROOT, dump, epoch, load, merge_coverage, services

IMPACTS = {"none", "minor", "major", "critical", "maintenance"}
CLOSED = {"resolved", "postmortem", "completed"}
DAY = 86400
LONG = 3 * DAY


def eased_at(raw):
    """회사가 '복구됐고 지켜보는 중'(monitoring)이라고 알린 시각. 그 뒤 다시 나빠졌으면 마지막 복구 알림.

    resolved_at은 공지를 닫은 시각이라 실제 복구보다 몇 시간씩 늦을 수 있다.
    """
    ups = sorted((epoch(u.get("display_at") or u["created_at"]), u.get("status")) for u in raw.get("incident_updates") or [])
    eased = None
    for t, status in ups:
        if status == "monitoring":
            eased = eased or t
        elif status in ("investigating", "identified"):
            eased = None
    return eased


def normalize(raw):
    """원본 공지 하나를 표준 형식으로 바꾼다. 의심스러운 값은 추측하지 않고 표시한다.

    created_at은 '등록' 시각이라 나중에 옮겨 적은 공지에서는 발생 시각이 아니다.
    실제 시각은 업데이트의 display_at에 남으므로 그것을 우선한다.
    """
    flags = []
    updates = [epoch(u.get("display_at") or u["created_at"])
               for u in raw.get("incident_updates") or [] if u.get("status") != "postmortem"]
    status = raw.get("status") or "unknown"
    ended = epoch(raw["resolved_at"]) if raw.get("resolved_at") else None
    if ended is None and status in CLOSED:
        ended = max(updates) if updates else epoch(raw["updated_at"])
        flags.append("end_estimated")
    times = updates + [epoch(raw.get("started_at") or raw["created_at"])]
    if ended is not None:
        times = [t for t in times if t <= ended] or [ended]
    started = min(times)
    closed = ended
    eased = eased_at(raw)
    if eased is not None and started < eased and (ended is None or eased < ended):
        ended = eased
    if ended is not None and ended == started:
        flags.append("duration_unknown")
    if ended is not None and ended - started > LONG:
        flags.append("over_72h")
    if epoch(raw["created_at"]) - (ended or started) > DAY:
        flags.append("registered_late")
    impact = raw.get("impact") or "unknown"
    if impact not in IMPACTS:
        flags.append("unknown_impact")
        impact = "unknown"
    return dict(incident_id=str(raw["id"]), name=raw["name"].strip(), impact=impact,
                status=status, started=started, ended=ended, closed=closed,
                url=raw.get("shortlink"),
                components=sorted({c["name"] for c in raw.get("components") or []}), flags=flags)


def observed_from(raws, items):
    """이 목록으로 '공지 없음'을 말할 수 있는 시작 시각. 믿을 수 없으면 None.

    목록은 등록순이므로 가장 오래된 등록 시각 이후만 관찰한 것이다. 과거 공지를 한꺼번에
    옮긴 흔적(같은 분에 늦은 등록 3건 이상)이 있으면 그 이후부터만 인정하고,
    그 뒤로 제때 등록된 공지가 하나도 없으면 운영 중인 피드로 보지 않는다.
    """
    created = [epoch(r["created_at"]) for r in raws]
    if not created:
        return None
    late = [c for c, i in zip(created, items) if "registered_late" in i["flags"]]
    batches = [m * 60 for m, n in Counter(c // 60 for c in late).items() if n >= 3]
    start = max([min(created)] + [b + 60 for b in batches])
    live = any(c >= start and "registered_late" not in i["flags"] for c, i in zip(created, items))
    return start if live else None


def feed_warning(raws, items, now):
    """'공지 없음'의 근거가 약한 피드를 표시한다. 기준은 경험적으로 정한 값이다."""
    created = sorted(epoch(r["created_at"]) for r in raws)
    if observed_from(raws, items) is None:
        return "no_live_notices"
    if sum("registered_late" not in i["flags"] for i in items) < 5:
        return "few_live_notices"
    longest = max(b - a for a, b in zip(created, created[1:]))
    if now - created[-1] > max(30 * DAY, 1.5 * longest):
        return "silent_too_long"
    return None


def save(con, service, raws, now):
    items = [normalize(r) for r in raws]
    for i in items:
        con.execute("INSERT OR REPLACE INTO incidents VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (service, i["incident_id"], i["name"], i["impact"], i["status"], i["started"], i["ended"], i["closed"],
                     i["url"], json.dumps(i["components"], ensure_ascii=False), json.dumps(i["flags"])))
    start = observed_from(raws, items)
    if start is not None and start < now:
        merge_coverage(con, service, start, now)
    con.execute("INSERT OR REPLACE INTO feed_quality VALUES(?,?)", (service, feed_warning(raws, items, now)))


def fetch(host, tries=3):
    req = urllib.request.Request(f"https://{host}/api/v2/incidents.json",
                                 headers={"User-Agent": "planb-status-collector"})
    for n in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=12) as r:
                return json.load(r)["incidents"]
        except Exception:
            if n == tries - 1:
                raise
            time.sleep(1 + n)


def main():
    hosts = {s["source"]: s["status_host"] for s in services()}

    def one(source):
        try:
            return source, fetch(hosts[source]), None
        except Exception as e:
            return source, None, f"{type(e).__name__}: {e}"[:200]

    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(one, hosts))
    now, failed = int(time.time()), []
    # 정규화 규칙이 바뀌면 다시 처리할 수 있도록 원본을 남긴다.
    archive = ROOT / "data" / "raw" / f"{now}.json"
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_text(json.dumps({k: raws for k, raws, _ in results}, ensure_ascii=False), "utf-8")
    con = load()
    for source, raws, err in results:
        try:
            if err:
                raise RuntimeError(err)
            with con:
                save(con, source, raws, now)
        except Exception as e:
            failed.append(source)
            print(f"실패 {source}: {e}")
    if len(failed) > len(results) // 2:
        print("절반 넘게 실패해 이력을 바꾸지 않았습니다.")
        return 1
    dump(con)
    print(f"수집 {len(results) - len(failed)}/{len(results)}곳")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
