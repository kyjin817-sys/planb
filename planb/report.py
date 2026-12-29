"""수집 품질과 재현 결과를 요약한다: python3 -m planb.report [도구 id ...]"""
import json
import sys
from datetime import datetime, timedelta, timezone

from . import genrank as g
from . import replay as r
from .store import load, services

KST = timezone(timedelta(hours=9))


def day(t):
    return datetime.fromtimestamp(t, KST).strftime("%Y-%m-%d")


def main(ids):
    con, svc = load(), services()
    tool = {s["id"]: s for s in svc}
    company = {s["id"]: s["company"] for s in svc}
    res = json.loads(g.RAW.read_text("utf-8"))
    print("도구 | 관찰 시작(KST) | 재현할 수 있는 major 이상 장애")
    for s in svc:
        c = con.execute("SELECT MIN(start) FROM coverage WHERE service=?", (s["source"],)).fetchone()[0]
        print(s["id"], "|", day(c) if c else "-", "|", len(r.outages(con, s)))
    warn = {x[0]: x[1] for x in con.execute("SELECT service,warning FROM feed_quality WHERE warning IS NOT NULL")}
    print("근거가 약한 피드:", warn)
    for p in ids:
        total, co = g.co_recommended(res, svc, p)
        others = [k for k, _ in co.most_common(8)]
        out = r.replay(con, tool[p], [tool[o] for o in others])
        print(f"\n[{p}] 나온 답변 {total}개, 재현할 major 이상 장애 {len(out)}건")
        for o in others:
            c = r.summarize(out, o)
            w = warn.get(tool[o]["source"])
            print(f"  {o}: 함께 추천 {co[o]} | 장애 공지 {c[r.INCIDENT]} · 공지 없음 {c[r.NO_NOTICE]} · 관찰 밖 {c[r.OUTSIDE]} · 확인 불가 {c[r.UNAVAILABLE]}"
                  + (" | 같은 회사" if company[o] == company[p] else "")
                  + (f" | 주의 {w}" if w else ""))


if __name__ == "__main__":
    main(sys.argv[1:] or ["notion", "cursor", "claude-code", "github-copilot", "claude", "jira"])
