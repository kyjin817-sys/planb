"""정적 사이트를 만든다: python3 -m planb.build [사이트 주소]"""
import html
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone

from . import replay as r
from .store import ROOT, load, services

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


NOTICES = [  # 원문: 노션 상태 페이지, 2026-10-23 "Users unable to access Notion"
    (1792726699, "노션에 로그인하거나 페이지를 여는 데 문제가 있습니다. 조사하고 있습니다."),
    (1792727689, "이제 로그인과 페이지 열기가 돌아왔을 것입니다. 안정적인지 지켜보고 있습니다."),
    (1792737870, "문제가 해결됐습니다. 로그인, 페이지 열기, 편집이 모두 정상입니다.")]


def drill_page(data, d, base):
    first, last = d["weeks"][0][0], d["weeks"][-1][0]
    span = f"측정 주 {first}~{last}"
    tools = "".join(
        f"<div><span><b>{e(t['name'])}</b><small><a href='{GENRANK}/e/{e(t['slug'])}'>AI 답 {d['wiki_answers']}개 중 {t['answers']}개가 언급</a><br>"
        f"{'그 16분 동안 ' + LABEL[t['state']] if t['tracked'] else '그때의 장애 기록은 확인하지 못함'}</small></span>"
        f"<button type=button data-tool='{e(t['name'])}'>여기로</button></div>" for t in d["tools"])
    q0 = next(q for q in d["questions"] if q["slug"] == "productivity-groupware-best-general-4")
    src = f"질문: <a href='{GENRANK}/q/{q0['slug']}'>{e(q0['text'])}</a> ({span}, 출처 GenRank.com). ‘공지된 장애 없음’은 정상이었다는 뜻이 아닙니다."
    qs = "".join(f"<li><a href='{GENRANK}/q/{q['slug']}'>{e(q['text'])}</a> {q['answers']}개</li>" for q in d["questions"][:6])
    body = (f"<p>AI 6곳에 도구를 추천해 달라고 물은 답변 중 <a href='{GENRANK}/e/notion-2'>노션</a>이 나온 {d['answers']}개를 확인했습니다. "
            f"문서를 백업하거나 내보낼 수 있는지 보라고 한 답은 {d['advised_backup']}개였습니다.</p><ul>{qs}</ul>"
            f"<p>{span}, 출처 GenRank.com. 관련 낱말로 찾은 문장을 읽고 셌습니다({d['checked']}). 장애를 물은 질문이 아니므로 AI가 모른다는 뜻은 아닙니다.</p>")
    now = next((t for t in data["tools"] if t["id"] == "notion"), None)
    if now:
        body += (f"<p>가장 최근 측정 주({data['week']})에는 노션이 AI 답변 {now['answers']}개에 나왔습니다. "
                 "이 숫자는 매주 자동으로 다시 셉니다. <a href='t/notion/'>노션과 함께 나온 도구 보기</a></p>")
    notices = "".join(f"<li><b>{kst(t, '%H:%M')}</b><span>{e(x)}</span></li>" for t, x in NOTICES)
    links = "".join(f"<li><a href='t/{x['id']}/'>{e(x['name'])}</a></li>" for x in data["tools"])
    ld = {"@context": "https://schema.org", "@type": "WebApplication", "name": "플랜B: 노션이 멈춘 16분 훈련", "url": base,
          "applicationCategory": "EducationalApplication", "operatingSystem": "Web", "inLanguage": "ko"}
    payload = {"start": d["start"], "eased": d["eased"], "notices": [{"at": t, "ko": x} for t, x in NOTICES]}
    out = (WEB / "drill.html").read_text("utf-8")
    for k, v in {"URL": base, "TOOLS": tools, "TOOLSRC": src, "FACT": f"노션이 나온 AI 답변 {d['answers']}개 중, 멈출 수 있다고 알려 준 답은 {d['warned_outage']}개",
                 "FACTBODY": body, "NOTICES": notices, "LINKS": links, "LD": json.dumps(ld, ensure_ascii=False),
                 "DATA": json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")}.items():
        out = out.replace("{{" + k + "}}", v)
    return out


def main(base="https://kyjin817-sys.github.io/planb/"):
    con = load()
    data = dataset(con, services(), json.loads((ROOT / "history" / "recommend.json").read_text("utf-8")))
    shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir()
    for f in ("style.css", "app.js", "drill.css", "drill.js"):
        shutil.copy(WEB / f, DIST / f)
    shutil.copytree(WEB / "og", DIST / "og")
    drill = json.loads((ROOT / "history" / "drill.json").read_text("utf-8"))
    (DIST / "index.html").write_text(drill_page(data, drill, base), "utf-8")
    for t in data["tools"]:
        d = DIST / "t" / t["id"]
        d.mkdir(parents=True)
        (d / "index.html").write_text(page(data, t, base, "../../", False), "utf-8")
    urls = [base] + [f"{base}t/{t['id']}/" for t in data["tools"]]
    (DIST / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                      + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>", "utf-8")
    (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n", "utf-8")
    print(f"페이지 {len(urls)}개:", ", ".join(t["id"] for t in data["tools"]))


if __name__ == "__main__":
    main(*sys.argv[1:])
