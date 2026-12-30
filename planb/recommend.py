"""GenRank 원문(data/)에서 공개해도 되는 집계값만 뽑는다: python3 -m planb.recommend"""
import json
from collections import Counter

from . import genrank as g
from .store import ROOT, services

OUT = ROOT / "history" / "recommend.json"


def summarize(results, svc):
    week = max(r["week_start"] for r in results if r["week_start"])
    results = [r for r in results if r["week_start"] == week]  # 측정 주를 섞지 않는다
    tools = {}
    rows = list(g.answers(results, svc))
    slugs = {}
    for r in results:
        for a in r["responses"]:
            for x in a["entities"]:
                slugs.setdefault(g.match(x["name"], svc), Counter())[x["slug"]] += 1
    top = {k: c.most_common(1)[0][0] for k, c in slugs.items() if k}
    for s in svc:
        total, co = g.co_recommended(results, svc, s["id"])
        mine = [(q, a) for q, a, t in rows if s["id"] in t]
        if not total:
            continue
        questions = {}
        for q, _ in mine:
            questions.setdefault(q["slug"], {"slug": q["slug"], "text": q["text"], "answers": 0})["answers"] += 1
        tools[s["id"]] = {
            "slug": top[s["id"]], "answers": total,
            "risk_answers": sum(bool(g.risk_sentences(a["response_text"])) for _, a in mine),
            "together": [{"id": k, "slug": top[k], "answers": n} for k, n in sorted(co.items(), key=lambda x: (-x[1], x[0]))],
            "questions": sorted(questions.values(), key=lambda x: (-x["answers"], x["slug"]))}
    return {"week": week, "answers": len(rows), "tools": tools}


def check(old, new):
    """측정이 덜 끝났거나 응답이 빠졌으면 지난 집계를 그대로 둔다."""
    if new["week"] < old["week"]:
        raise SystemExit(f"받은 측정 주 {new['week']}가 지금 쓰는 {old['week']}보다 오래됐습니다. 갱신하지 않습니다.")
    if new["answers"] < old["answers"] * 0.7:
        raise SystemExit(f"답변이 {old['answers']}개에서 {new['answers']}개로 크게 줄었습니다. 갱신하지 않습니다.")


if __name__ == "__main__":
    data = summarize(json.loads(g.RAW.read_text("utf-8")), services())
    if OUT.exists():
        check(json.loads(OUT.read_text("utf-8")), data)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(f"도구 {len(data['tools'])}개, 측정 주 {data['week']}")
