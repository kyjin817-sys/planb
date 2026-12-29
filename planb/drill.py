"""노션 훈련에 쓸 값을 GenRank 답변 4주치에서 뽑는다: python3 -m planb.drill

원문(data/notion_4w.json)은 공개하지 않고 집계와 링크만 history/drill.json에 남긴다.
"""
import json
from collections import Counter

from . import genrank as g
from .store import ROOT, load, services
from .replay import UNAVAILABLE, state

RAW = ROOT / "data" / "notion_4w.json"
OUT = ROOT / "history" / "drill.json"
QUESTION = "productivity-groupware-best-general-4"  # 사내 위키로 쓰기 좋은 툴 뭐 있어?
INCIDENT = "01M5KDD3F5QY6FNBRV6P3RK4PK"
# 답변에서 관련 문장을 찾아 사람이 읽고 센 값. 답변이 바뀌면 다시 읽어야 한다.
REVIEW = {"answers": 126, "warned_outage": 0, "advised_backup": 2, "checked": "2026-12-29"}


def summarize(results, svc, con):
    rows = [(q, a) for q, a, t in g.answers(results, svc) if "notion" in t]
    if len(rows) != REVIEW["answers"]:
        raise SystemExit(f"답변 수가 {REVIEW['answers']}개에서 {len(rows)}개로 바뀌었습니다. 문장을 다시 읽고 REVIEW를 고치세요.")
    by = {s["id"]: s for s in svc}
    inc = con.execute("SELECT * FROM incidents WHERE service='notion' AND incident_id=?", (INCIDENT,)).fetchone()
    wiki = [a for q, a in rows if q["slug"] == QUESTION]
    count, slug = Counter(), {}
    for a in wiki:
        for e in {x["slug"]: x for x in a["entities"]}.values():
            if g.match(e["name"], svc) != "notion":
                count[e["name"]] += 1
                slug[e["name"]] = e["slug"]
    tools = []
    for name, n in count.most_common(4):
        sid = g.match(name, svc)
        tools.append({"name": name, "slug": slug[name], "answers": n,
                      "state": state(con, by[sid], inc["started"], inc["ended"])[0] if sid else UNAVAILABLE,
                      "tracked": bool(sid)})
    qs = Counter((q["slug"], q["text"]) for q, _ in rows)
    weeks = Counter(a["week_start"] for _, a in rows)
    return {**REVIEW, "weeks": sorted(weeks.items()), "wiki_answers": len(wiki), "tools": tools,
            "questions": [{"slug": s, "text": t, "answers": n} for (s, t), n in qs.most_common()],
            "start": inc["started"], "eased": inc["ended"], "closed": inc["closed"]}


if __name__ == "__main__":
    d = summarize(json.loads(RAW.read_text("utf-8")), services(), load())
    OUT.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(d["tools"], d["weeks"])
