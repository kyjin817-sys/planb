"""정적 사이트를 만든다: python3 -m planb.build [사이트 주소]"""
import html
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone

from . import replay as r
from .store import ROOT, epoch, load, services

KST = timezone(timedelta(hours=9))
DIST, WEB = ROOT / "dist", ROOT / "web"
GENRANK = "https://www.genrank.com/ko-kr"
LABEL = {r.INCIDENT: "장애 공지 있음", r.NO_NOTICE: "공지된 장애 없음",
         r.OUTSIDE: "기록 기간 밖", r.UNAVAILABLE: "확인 불가"}
WARN = {"no_live_notices": "실시간으로 올라온 공지를 찾지 못했습니다.",
        "few_live_notices": "제때 올라온 공지가 적어 '공지 없음'의 근거가 약합니다.",
        "silent_too_long": "평소보다 오래 새 공지가 없어 '공지 없음'의 근거가 약합니다."}
e = html.escape


def kst(t, fmt="%Y-%m-%d %H:%M"):
    return datetime.fromtimestamp(t, KST).strftime(fmt)


def length(sec):
    m = max(1, round(sec / 60))
    h, m = divmod(m, 60)
    return " ".join(x for x in (f"{h}시간" if h else "", f"{m}분" if m else "") if x)


def dataset(con, svc, rec, now=None):
    """화면에 필요한 값을 미리 계산한다. 판정 규칙은 replay.py 한 곳에만 둔다."""
    by = {s["id"]: s for s in svc}
    warn = dict(con.execute("SELECT service,warning FROM feed_quality WHERE warning IS NOT NULL").fetchall())
    tools = []
    for s in svc:
        g = rec["tools"].get(s["id"])
        outs = r.outages(con, s)
        together = [t for t in (g or {}).get("together", []) if t["answers"] >= 2][:6]
        # 옮겨 적은 옛 공지만 있는 페이지는 비교 대상으로만 쓴다.
        if warn.get(s["source"]) == "no_live_notices" or not outs or not together or g["answers"] < 5:
            continue
        items = []
        for o in outs:
            lanes = []
            for t in together:
                st, hits = r.state(con, by[t["id"]], o["started"], o["ended"], now)
                cuts = [[max(h["started"], o["started"]) - o["started"],
                         min(h["ended"] or o["ended"], o["ended"]) - o["started"]] for h in hits] if st == r.INCIDENT else []
                lanes.append({"state": st, "cuts": cuts, "notice": hits[0]["name"] if hits else None})
            items.append({"name": o["name"], "impact": o["impact"], "start": o["started"],
                          "sec": o["ended"] - o["started"], "when": kst(o["started"]), "url": o["url"], "lanes": lanes})
        first = con.execute("SELECT MIN(start) FROM coverage WHERE service=?", (s["source"],)).fetchone()[0]
        tools.append({
            "id": s["id"], "name": s["name"], "status": f"https://{s['status_host']}",
            "since": kst(first, "%Y-%m-%d") if first else None, "warn": WARN.get(warn.get(s["source"])),
            "excluded": r.excluded(con, s), "slug": g["slug"], "answers": g["answers"], "risk": g["risk_answers"], "questions": g["questions"][:4],
            "together": [{**t, "name": by[t["id"]]["name"], "same": by[t["id"]]["company"] == s["company"],
                          "warn": WARN.get(warn.get(by[t["id"]]["source"]))} for t in together],
            "outages": items})
    return {"week": rec["week"], "labels": LABEL, "tools": sorted(tools, key=lambda t: -t["answers"])}


def table(t):
    head = "".join(f"<th scope=col><a href='{GENRANK}/e/{e(x['slug'])}'>{e(x['name'])}</a></th>" for x in t["together"])
    rows = "".join(
        f"<tr><th scope=row>{o['when']}<span>{e(o['name'])}</span></th><td>{length(o['sec'])}</td>"
        + "".join(f"<td class='s-{l['state']}'>{LABEL[l['state']]}</td>" for l in o["lanes"]) + "</tr>"
        for o in t["outages"])
    return (f"<div class=scroll tabindex=0 role=region aria-label='{e(t['name'])} 장애 기록 표'><table><thead><tr>"
            f"<th scope=col>{e(t['name'])} 장애 (한국 시간)</th><th scope=col>길이</th>{head}</tr></thead><tbody>{rows}</tbody></table></div>")


def sources(t, week):
    qs = "".join(f"<li><a href='{GENRANK}/q/{e(q['slug'])}'>{e(q['text'])}</a> 답변 {q['answers']}개</li>" for q in t["questions"])
    risk = (f"이 답변 중 장애나 가동률 관련 표현이 나온 것은 {t['risk']}개입니다." if t["risk"]
            else "이 답변 중 장애나 가동률을 언급한 것은 없었습니다.")
    warn = f"<p>{t['warn']}</p>" if t["warn"] else ""
    since = f"{t['since']} 이후 기록을 봅니다." if t["since"] else ""
    return (f"<section class=sources><h2>어디서 온 기록인가요?</h2><div><h3>AI 추천</h3><p>{week} 주 측정에서 <a href='{GENRANK}/e/{e(t['slug'])}'>{e(t['name'])}</a> 이름이 나온 "
            f"AI 답변은 {t['answers']}개입니다. 거기서 함께 나온 도구를 보여 줍니다. {risk} 키워드로 센 값입니다.</p><ul>{qs}</ul>"
            f"<p>출처: <a href='{GENRANK}'>GenRank.com</a>. 함께 추천됐다고 기능이 같은 것은 아닙니다.</p></div>"
            f"<div><h3>장애 기록</h3><p><a href='{t['status']}'>{e(t['name'])} 공식 상태 페이지</a>에 회사가 직접 올린 공지입니다. "
            f"{since} 심각도가 major 이상이고 시작과 끝이 분명한 공지만 다루며, 일부 기능만 멈춘 경우도 들어 있습니다. 끝은 회사가 복구를 알리고 지켜보기 시작한 시각이고, 그런 알림이 없으면 공지를 닫은 시각입니다.</p>{warn}"
            "<p>‘공지된 장애 없음’은 정상이었다는 뜻이 아닙니다. 시간이 겹쳐도 원인이 같다고 볼 수 없고, 앞으로의 장애를 예측하지도 않습니다.</p></div></section>")


def page(data, t, base, root, home):
    n = len(t["outages"])
    title = "플랜B: 마감 전에 쓰던 도구가 멈춘다면" if home else f"{t['name']} 장애 때 다른 도구는? 과거 기록 {n}건 | 플랜B"
    desc = (f"{t['name']}의 과거 주요 장애 {n}건을 마감 시간에 맞춰 재현하고, AI가 함께 추천한 "
            f"{', '.join(x['name'] for x in t['together'][:3])}의 당시 공지 상태를 보여 줍니다.")
    path = "" if home else f"t/{t['id']}/"
    ld = {"@context": "https://schema.org", "@type": "WebApplication" if home else "Dataset", "name": title,
          "description": desc, "url": base + path, "inLanguage": "ko"}
    opts = "".join(f"<option value='{x['id']}'{' selected' if x is t else ''}>{e(x['name'])}</option>" for x in data["tools"])
    links = "".join(f"<li><a href='{root}t/{x['id']}/'{' aria-current=page' if x is t and not home else ''}>{e(x['name'])}</a></li>" for x in data["tools"])
    body = (WEB / "page.html").read_text("utf-8")
    h1 = "마감 전에 쓰던 도구가 멈춘다면" if home else f"마감 전에 {e(t['name'])} 장애가 난다면"
    for k, v in {"TITLE": e(title), "DESC": e(desc), "URL": base + path, "ROOT": root, "H1": h1, "OPTIONS": opts,
                 "TABLE": table(t), "SOURCES": sources(t, data["week"]), "LINKS": links, "NAME": e(t["name"]), "OG": f"{base}og/{t['id'] if (WEB / 'og' / (t['id'] + '.png')).exists() else 'home'}.png",
                 "LD": json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c"),
                 "DATA": json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")}.items():
        body = body.replace("{{" + k + "}}", v)
    return body


def drill_tools(con, by, s, inc, rec, review):
    """옮겨 갈 후보와 그때 상태. 노션은 4주치 집계를, 나머지는 매주 갱신되는 추천 집계를 쓴다."""
    if s["id"] == "notion":
        total, raw = review["wiki_answers"], review["tools"]
        tools = [{"name": t["name"], "slug": t["slug"], "answers": t["answers"], "state": t["state"], "id": None} for t in raw]
    else:
        g = rec["tools"][s["tool"]]
        total, tools = g["answers"], []
        for t in g["together"]:
            if t["answers"] >= total * 0.25 and len(tools) < 4:  # 가끔 한 번 나온 도구는 대안으로 보지 않는다
                st, hits = r.state(con, by[t["id"]], inc["started"], inc["ended"])
                tools.append({**t, "name": by[t["id"]]["name"], "state": st, "at": hits[0]["started"] if st == r.INCIDENT else None})
    for t in tools:
        t["down"] = t["state"] == r.INCIDENT and t["id"] in s["down"]  # 공지를 읽고 실제로 막혔다고 확인한 것만
        t["then"] = (f"{kst(t['at'], '%H:%M')}에 장애 공지가 올라왔습니다. {s['down'][t['id']]}" if t["down"] else
                     {r.INCIDENT: "그 시간에 다른 장애 공지가 있었습니다.", r.NO_NOTICE: "그 시간에 공지된 장애는 없었습니다.",
                      r.OUTSIDE: "그 시간의 장애 기록은 갖고 있지 않습니다.", r.UNAVAILABLE: "그때의 장애 기록은 확인하지 못했습니다."}[t["state"]])
    return total, tools


def drill_facts(s, total, tools, review, rec, root):
    """(제목, 본문): AI 답변에서 센 사실."""
    week = rec["week"]
    if s["id"] == "notion":
        span = f"측정 주 {review['weeks'][0][0]}~{review['weeks'][-1][0]}"
        qs = "".join(f"<li><a href='{GENRANK}/q/{q['slug']}'>{e(q['text'])}</a> {q['answers']}개</li>" for q in review["questions"][:6])
        body = (f"<p>AI 6곳에 도구를 추천해 달라고 물은 답변 중 <a href='{GENRANK}/e/notion-2'>노션</a>이 나온 {review['answers']}개를 확인했습니다. "
                f"문서를 백업하거나 내보낼 수 있는지 보라고 한 답은 {review['advised_backup']}개였습니다.</p><ul>{qs}</ul>"
                f"<p>{span}, 출처 GenRank.com. 관련 낱말로 찾은 문장을 읽고 셌습니다({review['checked']}). 장애를 물은 질문이 아니므로 AI가 모른다는 뜻은 아닙니다.</p>"
                f"<p>가장 최근 측정 주({week})에는 노션이 AI 답변 {rec['tools']['notion']['answers']}개에 나왔습니다. "
                f"이 숫자는 매주 자동으로 다시 셉니다. <a href='{root}t/notion/'>노션과 함께 나온 도구 보기</a></p>")
        q0 = review["questions"][0]
        return f"노션이 나온 AI 답변 {review['answers']}개 중, 멈출 수 있다고 알려 준 답은 {review['warned_outage']}개", body, q0, span
    g = rec["tools"][s["tool"]]
    down = [t for t in tools if t["down"]]
    lead = down[0] if down else tools[0]
    head = f"{s['subj']} 나온 AI 답변 {total}개 중 {lead['answers']}개가 {lead['name']}도 말했습니다"
    head += ". 그날은 함께 멈췄습니다" if down else ""
    qs = "".join(f"<li><a href='{GENRANK}/q/{q['slug']}'>{e(q['text'])}</a> {q['answers']}개</li>" for q in g["questions"][:6])
    risk = (f"장애나 가동률 관련 낱말이 든 답은 {g['risk_answers']}개였습니다." if g["risk_answers"] else "장애나 가동률 관련 낱말이 든 답은 하나도 없었습니다.")
    body = (f"<p>AI 6곳에 도구를 추천해 달라고 물은 답변 중 <a href='{GENRANK}/e/{g['slug']}'>{e(s['name'])}</a> 이름이 나온 것은 {total}개입니다. {risk}</p><ul>{qs}</ul>"
            f"<p>측정 주 {week}, 출처 GenRank.com. 매주 자동으로 다시 셉니다. 장애를 물은 질문이 아니므로 AI가 모른다는 뜻은 아닙니다. "
            f"<a href='{root}t/{s['tool']}/'>{e(s['name'])} 장애 기록 전체 보기</a></p>")
    return head, body, g["questions"][0], f"측정 주 {week}"


def drill_page(con, svc, data, rec, review, s, drills, base):
    by = {x["id"]: x for x in svc}
    root = "../" * s["path"].count("/")
    inc = con.execute("SELECT * FROM incidents WHERE service=? AND incident_id=?", (by[s["tool"]]["source"], s["incident"])).fetchone()
    status = f"https://{by[s['tool']]['status_host']}"
    total, tools = drill_tools(con, by, s, inc, rec, review)
    fact, body, q0, span = drill_facts(s, total, tools, review, rec, root)
    rows = "".join(
        f"<div><span><b>{e(t['name'])}</b><small><a href='{GENRANK}/e/{e(t['slug'])}'>AI 답 {total}개 중 {t['answers']}개가 언급</a></small></span>"
        f"<button type=button data-tool='{e(t['name'])}'>여기로</button></div>" for t in tools)
    src = f"질문: <a href='{GENRANK}/q/{q0['slug']}'>{e(q0['text'])}</a>{'' if s['id'] == 'notion' else ' 등'} ({span}, 출처 GenRank.com)."
    then = ("<ul class=then>" + "".join(f"<li{' class=down' if t['down'] else ''}>{e(t['name'])}: {e(t['then'])}</li>" for t in tools)
            + "</ul><p>AI가 함께 말한 도구의 그때 기록입니다. ‘공지된 장애 없음’은 정상이었다는 뜻이 아니고, 시간이 겹쳐도 원인이 같다고 볼 수 없습니다.</p>")
    notices = [(epoch(t), x) for t, x in s["notices"]]
    ld = {"@context": "https://schema.org", "@type": "WebApplication", "name": f"플랜B: {s['title']}", "url": base + s["path"],
          "applicationCategory": "EducationalApplication", "operatingSystem": "Web", "inLanguage": "ko"}
    payload = {"start": inc["started"], "eased": inc["ended"], "name": s["name"], "subj": s["subj"], "title": s["title"], "status": status,
               "notices": [{"at": t, "ko": x} for t, x in notices], "names": {"t1": s["t1"][4], "t2": s["t2"][4], "t3": "옮겨 쓸 곳"},
               "no": {"t1": s["t1"][3], "t2": s["t2"][3], "t3": "로그인할 수 있는 다른 도구가 없습니다."},
               "todo": s["todo"], "copy": s["t2copy"], "copied": s["t2done"], "help": s["help"], "ask": s["ask"], "cal": s["cal"],
               "then": {t["name"]: {"down": t["down"], "text": t["then"], "sec": max(0, t["at"] - inc["started"]) if t["down"] else 0} for t in tools}}
    og = s["id"] if (WEB / "og" / f"drill-{s['id']}.png").exists() else None
    out = (WEB / "drill.html").read_text("utf-8")
    for k, v in {"URL": base + s["path"], "ROOT": root, "OG": f"{base}og/{'drill-' + og if og else 'home'}.png", "TITLE": e(s["title"]), "LEAD": e(s["lead"]),
                 "OGDESC": e(s["og"]), "WITH": e(s["with"]), "NAME": e(s["name"]), "TOPIC": e(s["topic"]), "STATUS": status, "AFTER": e(s["after"]), "THEN": then,
                 "DOC0": e(s["doc"][0]), "DOC1": e(s["doc"][1]), "DOC2": e(s["doc"][2]), "BLANK0": e(s["blank"][0]), "BLANK1": e(s["blank"][1]),
                 "T1H": e(s["t1"][0]), "T1P": e(s["t1"][1]), "T1NO": e(s["t1"][2]), "T2H": e(s["t2"][0]), "T2P": e(s["t2"][1]), "T2NO": e(s["t2"][2]),
                 "T3P": e(s["t3lead"]), "TOOLS": rows, "TOOLSRC": src, "FACT": e(fact), "FACTBODY": body,
                 "DRILLS": "".join(f"<a href='{root + x['path'] or './'}'><b>{e(x['name'])}</b>{e(x['pick'])}</a>" for x in drills if x is not s),
                 "NOTICES": "".join(f"<li><b>{kst(t, '%H:%M')}</b><span>{e(x)}</span></li>" for t, x in notices),
                 "LINKS": "".join(f"<li><a href='{root}t/{x['id']}/'>{e(x['name'])}</a></li>" for x in data["tools"]),
                 "LD": json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c"),
                 "DATA": json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")}.items():
        out = out.replace("{{" + k + "}}", v)
    return out


def main(base="https://kyjin817-sys.github.io/planb/"):
    con = load()
    svc, rec = services(), json.loads((ROOT / "history" / "recommend.json").read_text("utf-8"))
    data = dataset(con, svc, rec)
    shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir()
    for f in ("style.css", "app.js", "drill.css", "drill.js"):
        shutil.copy(WEB / f, DIST / f)
    shutil.copytree(WEB / "og", DIST / "og")
    review = json.loads((ROOT / "history" / "drill.json").read_text("utf-8"))
    drills = json.loads((ROOT / "config" / "drills.json").read_text("utf-8"))
    for s in drills:
        (DIST / s["path"]).mkdir(parents=True, exist_ok=True)
        (DIST / s["path"] / "index.html").write_text(drill_page(con, svc, data, rec, review, s, drills, base), "utf-8")
    for t in data["tools"]:
        d = DIST / "t" / t["id"]
        d.mkdir(parents=True)
        (d / "index.html").write_text(page(data, t, base, "../../", False), "utf-8")
    urls = [base + s["path"] for s in drills] + [f"{base}t/{t['id']}/" for t in data["tools"]]
    (DIST / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                      + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>", "utf-8")
    (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n", "utf-8")
    print(f"페이지 {len(urls)}개:", ", ".join(t["id"] for t in data["tools"]))


if __name__ == "__main__":
    main(*sys.argv[1:])
