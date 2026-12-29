"""GenRank 답변 원문을 받아 '같은 답변에서 함께 추천된 도구'를 센다: python3 -m planb.genrank

원문은 data/에만 두고 저장소에는 올리지 않는다. 출처: GenRank.com
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter

from .store import ROOT, services

BASE = "https://www.genrank.com/api/v2"
RAW = ROOT / "data" / "genrank.json"
RISK = re.compile(
    r"(?:서비스|서버|시스템|접속|클라우드) ?장애|장애 ?(?:발생|대비|대응|복구|이력)|가동률|가용성|"
    r"다운타임|업타임|(?<![A-Za-z])(?:uptime|downtime|outage|SLA)(?![A-Za-z])|서비스 중단|먹통", re.I)


def get(path, **q):
    q["language"] = "ko"
    req = urllib.request.Request(
        f"{BASE}{path}?{urllib.parse.urlencode(q)}",
        headers={"Authorization": "Bearer " + os.environ["GENRANK_API_KEY"], "User-Agent": "planb"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def match(name, svc):
    """엔티티 이름을 도구 id로 바꾼다. 긴 별칭을 먼저 보고, 영문은 단어 경계를 지킨다 (Dropbox != Box)."""
    pairs = sorted(((a, s["id"]) for s in svc for a in s["aliases"]), key=lambda p: -len(p[0]))
    for alias, sid in pairs:
        if re.search(rf"(?<![A-Za-z]){re.escape(alias)}(?![A-Za-z])", name, re.I):
            return sid
    return None


def risk_sentences(text):
    return [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n", text or "") if RISK.search(p)]


def answers(results, svc):
    for q in results:
        for a in q["responses"]:
            if a["status"] == "ok" and a.get("response_text"):
                tools = {t for t in (match(e["name"], svc) for e in a["entities"]) if t}
                yield q["question"], a, tools


def co_recommended(results, svc, primary):
    """주 도구가 나온 답변 수와, 그 답변들에서 함께 나온 도구별 답변 수."""
    total, c = 0, Counter()
    for _, _, tools in answers(results, svc):
        if primary in tools:
            total += 1
            c.update(tools - {primary})
    return total, c


def main():
    cats = json.loads((ROOT / "config" / "categories.json").read_text("utf-8"))
    slugs = []
    for k in cats:
        slugs += [q["slug"] for q in get(f"/categories/{k}/questions", limit=200)["questions"]
                  if q["status"] == "active" and not q.get("region_id")]
    slugs, res = list(dict.fromkeys(slugs)), []
    for i in range(0, len(slugs), 50):
        res += get("/questions/results", slugs=",".join(slugs[i:i + 50]))["results"]
    RAW.parent.mkdir(exist_ok=True)
    RAW.write_text(json.dumps(res, ensure_ascii=False), "utf-8")
    empty = sum(1 for r in res if not r["responses"])
    weeks = sorted({r["week_start"] for r in res if r["week_start"]})
    n = sum(1 for _ in answers(res, services()))
    print(f"질문 {len(res)}개 (답변 없음 {empty}개), 답변 {n}개, 측정 주 {weeks}")


def fetch_weeks(tool, weeks, out):
    """이번 주에 이 도구가 나온 질문을 지난 주들에서도 받는다: python3 -m planb.genrank notion 2026-12-20 ..."""
    svc, now = services(), json.loads(RAW.read_text("utf-8"))
    slugs = sorted({q["slug"] for q, _, t in answers(now, svc) if tool in t})
    res = [r for r in now if r["question"]["slug"] in slugs]
    for i, (s, w) in enumerate((s, w) for w in weeks for s in slugs):
        if i:
            time.sleep(2.1)  # 분당 30건 한도
        res.append(get(f"/questions/{s}/results", week=w))
    out.write_text(json.dumps(res, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    if len(sys.argv) > 2:
        fetch_weeks(sys.argv[1], sys.argv[2:], ROOT / "data" / f"{sys.argv[1]}_{len(sys.argv) - 1}w.json")
    else:
        main()
