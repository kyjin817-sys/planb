from datetime import datetime, timezone

import pytest

from planb import genrank as g
from planb import replay as r
from planb.collect import feed_warning, normalize, save
from planb.store import connect, dump, epoch, load, merge_coverage

DAY = 86400
T0 = epoch("2026-12-01T00:00:00Z")


def iso(t):
    return None if t is None else datetime.fromtimestamp(t, timezone.utc).isoformat()


def raw(i, start, end, impact="major", **k):
    return {"id": i, "name": f"inc {i}", "impact": impact, "status": "resolved" if end else "investigating",
            "created_at": iso(start), "started_at": iso(start), "resolved_at": iso(end),
            "updated_at": iso(end or start), **k}


def tool(source, *components):
    return {"id": source, "source": source, "components": list(components)}


@pytest.fixture
def con():
    return connect(":memory:")


def test_timezones_become_same_instant():
    assert epoch("2026-12-01T09:00:00+09:00") == epoch("2026-12-01T00:00:00Z")
    with pytest.raises(ValueError):
        epoch("2026-12-01T00:00:00")


def test_four_states(con):
    save(con, "a", [raw("1", T0, T0 + 3600)], T0 + 10 * DAY)
    end = T0 + 10 * DAY
    assert r.state(con, tool("a"), T0 + 60, T0 + 120, end)[0] == r.INCIDENT
    assert r.state(con, tool("a"), T0 + DAY, T0 + DAY + 60, end)[0] == r.NO_NOTICE
    assert r.state(con, tool("a"), T0 - DAY, T0 - DAY + 60, end)[0] == r.OUTSIDE
    assert r.state(con, tool("none"), T0, T0 + 60, end)[0] == r.UNAVAILABLE


def test_partially_observed_is_not_reported_as_no_notice(con):
    merge_coverage(con, "a", T0, T0 + DAY)
    assert r.state(con, tool("a"), T0 + DAY - 60, T0 + DAY + 60)[0] == r.OUTSIDE


def test_touching_incidents_do_not_overlap(con):
    save(con, "a", [raw("1", T0, T0 + 3600)], T0 + DAY)
    assert r.state(con, tool("a"), T0 + 3600, T0 + 7200)[0] == r.NO_NOTICE


def test_collection_gap_is_kept(con):
    merge_coverage(con, "a", T0, T0 + DAY)
    merge_coverage(con, "a", T0 + 5 * DAY, T0 + 6 * DAY)
    assert r.state(con, tool("a"), T0 + 2 * DAY, T0 + 2 * DAY + 60)[0] == r.OUTSIDE
    merge_coverage(con, "a", T0 + DAY, T0 + 5 * DAY)
    assert con.execute("SELECT COUNT(*) FROM coverage").fetchone()[0] == 1


def test_recollecting_updates_without_duplicates(con):
    save(con, "a", [raw("1", T0, None)], T0 + 3600)
    assert r.state(con, tool("a"), T0 + 60, T0 + 120, T0 + 3600)[0] == r.INCIDENT
    save(con, "a", [raw("1", T0, T0 + 1800)], T0 + 7200)
    assert con.execute("SELECT COUNT(*),MAX(ended) FROM incidents").fetchone()[:] == (1, T0 + 1800)


def test_old_incident_survives_when_feed_drops_it(con):
    save(con, "a", [raw("1", T0, T0 + 60)], T0 + DAY)
    save(con, "a", [raw("2", T0 + DAY - 60, T0 + DAY)], T0 + 2 * DAY)
    assert r.state(con, tool("a"), T0, T0 + 30)[0] == r.INCIDENT


def test_suspicious_values_are_flagged():
    assert "over_72h" in normalize(raw("1", T0, T0 + 4 * DAY))["flags"]
    assert "unknown_impact" in normalize(raw("1", T0, T0 + 60, impact="weird"))["flags"]
    x = raw("1", T0, None, status="resolved", updated_at="2026-12-01T01:00:00Z")
    assert "end_estimated" in normalize(x)["flags"] and normalize(x)["ended"] == T0 + 3600


def test_informational_notice_is_not_an_outage(con):
    save(con, "a", [raw("1", T0, T0 + 3600, impact="none")], T0 + DAY)
    assert r.state(con, tool("a"), T0 + 60, T0 + 120)[0] == r.NO_NOTICE


def test_replay_counts(con):
    save(con, "a", [raw("1", T0, T0 + 60), raw("2", T0 + DAY, T0 + DAY + 60)], T0 + 2 * DAY)
    save(con, "b", [raw("9", T0 + DAY, T0 + DAY + 30)], T0 + 2 * DAY)
    s = r.summarize(r.replay(con, tool("a"), [tool("b")]), "b")
    assert (s[r.INCIDENT], s[r.NO_NOTICE], s[r.OUTSIDE]) == (1, 0, 1)


SVC = [{"id": "box", "aliases": ["Box"]}, {"id": "canva", "aliases": ["Canva", "캔바"]}]


def test_names_match_on_word_boundary():
    assert g.match("Dropbox", SVC) is None and g.match("Canvas LMS", SVC) is None
    assert g.match("캔바 (Canva)", SVC) == "canva" and g.match("Box", SVC) == "box"


def test_risk_words_do_not_match_slack():
    assert g.risk_sentences("Slack은 좋습니다.") == []
    assert g.risk_sentences("SLA를 보세요. 좋습니다.") == ["SLA를 보세요."]


def test_co_recommended_counts_answers_not_mentions():
    ans = lambda *n: {"status": "ok", "response_text": "x", "entities": [{"name": i} for i in n]}
    res = [{"question": {}, "responses": [ans("Box", "Canva", "캔바"), ans("Canva"), ans("Box")]}]
    assert g.co_recommended(res, SVC, "box") == (2, {"canva": 1})


def imported(i, start, end, created):
    """ClickUp·Perplexity 형태: started_at 없이 과거 공지를 나중에 등록."""
    x = raw(i, start, end)
    up = [{"status": "resolved", "created_at": iso(created), "display_at": iso(end)},
          {"status": "investigating", "created_at": iso(created), "display_at": iso(start)}]
    return {**x, "started_at": None, "created_at": iso(created), "incident_updates": up}


def test_imported_notice_recovers_real_time():
    n = normalize(imported("1", T0, T0 + 3600, T0 + 30 * DAY))
    assert (n["started"], n["ended"], n["flags"]) == (T0, T0 + 3600, ["registered_late"])


def test_feed_with_only_imports_is_not_called_quiet(con):
    save(con, "a", [imported(str(k), T0 + k * DAY, T0 + k * DAY + 60, T0 + 30 * DAY) for k in range(5)], T0 + 60 * DAY)
    assert r.state(con, tool("a"), T0 + 40 * DAY, T0 + 40 * DAY + 60)[0] == r.UNAVAILABLE
    assert r.state(con, tool("a"), T0, T0 + 30)[0] == r.INCIDENT


def test_coverage_starts_after_bulk_import(con):
    old = [imported(str(k), T0 + k * DAY, T0 + k * DAY + 60, T0 + 30 * DAY) for k in range(5)]
    save(con, "a", old + [raw("live", T0 + 50 * DAY, T0 + 50 * DAY + 60)], T0 + 60 * DAY)
    assert r.state(con, tool("a"), T0 + 20 * DAY, T0 + 20 * DAY + 60)[0] == r.OUTSIDE
    assert r.state(con, tool("a"), T0 + 40 * DAY, T0 + 40 * DAY + 60)[0] == r.NO_NOTICE


def test_unknown_duration_withholds_judgement(con):
    x = raw("1", T0 + 5 * DAY, T0 + 5 * DAY)
    x["started_at"] = iso(T0 + 5 * DAY + 7200)  # Render 형태: 시작이 종료보다 늦음
    save(con, "a", [raw("0", T0, T0 + 60), x], T0 + 10 * DAY)
    assert "duration_unknown" in normalize(x)["flags"]
    assert r.state(con, tool("a"), T0 + 5 * DAY + 3600, T0 + 5 * DAY + 7200)[0] == r.UNAVAILABLE
    assert r.state(con, tool("a"), T0 + 8 * DAY, T0 + 8 * DAY + 60)[0] == r.NO_NOTICE
    assert [i["incident_id"] for i, _ in r.replay(con, tool("a"), [])] == ["0"]


def test_weak_feeds_are_warned():
    w = lambda raws, now: feed_warning(raws, [normalize(x) for x in raws], now)
    weekly = [raw(str(k), T0 + k * 7 * DAY, T0 + k * 7 * DAY + 60) for k in range(6)]
    assert w(weekly, T0 + 40 * DAY) is None
    assert w(weekly, T0 + 100 * DAY) == "silent_too_long"
    assert w(weekly[:3], T0 + 20 * DAY) == "few_live_notices"
    assert w([], T0) == "no_live_notices"


def test_products_on_one_status_page_are_separated(con):
    save(con, "gh", [raw("1", T0, T0 + 3600, components=[{"name": "Actions"}]),
                     raw("2", T0 + DAY, T0 + DAY + 3600)], T0 + 2 * DAY)
    at = lambda t, *c: r.state(con, tool("gh", *c), t + 60, t + 120, T0 + 2 * DAY)[0]
    assert at(T0, "Actions") == r.INCIDENT and at(T0, "Copilot") == r.NO_NOTICE
    assert at(T0 + DAY, "Copilot") == r.UNAVAILABLE  # 어느 제품인지 적히지 않은 공지
    assert [i["incident_id"] for i in r.outages(con, tool("gh", "Actions"))] == ["1"]


def test_longer_product_name_wins():
    svc = [{"id": "claude", "aliases": ["Claude"]}, {"id": "claude-code", "aliases": ["Claude Code"]}]
    assert g.match("Claude Code Review", svc) == "claude-code" and g.match("Claude Team", svc) == "claude"


def test_history_round_trip(con, tmp_path):
    save(con, "a", [raw(str(k), T0 + k * DAY, T0 + k * DAY + 60) for k in range(3)], T0 + 4 * DAY)
    dump(con, tmp_path / "h.json")
    again = load(tmp_path / "h.json")
    for t in ("incidents", "coverage", "feed_quality"):
        q = f"SELECT * FROM {t} ORDER BY 1,2"
        assert [tuple(x) for x in con.execute(q)] == [tuple(x) for x in again.execute(q)]


def test_dataset_reports_excluded_and_keeps_states(con):
    from planb.build import dataset
    a = [raw("1", T0, T0 + 3600), raw("long", T0 + DAY, T0 + 5 * DAY)]
    save(con, "a", a, T0 + 10 * DAY)
    svc = [{**tool("a"), "name": "A", "company": "X", "status_host": "a.test"},
           {**tool("b"), "name": "B", "company": "X", "status_host": "b.test"}]
    rec = {"week": "2026-12-27", "tools": {"a": {"slug": "a", "answers": 9, "risk_answers": 0, "questions": [],
                                                  "together": [{"id": "b", "slug": "b", "answers": 3}]}}}
    t = dataset(con, svc, rec, T0 + 10 * DAY)["tools"][0]
    assert (len(t["outages"]), t["excluded"]) == (1, 1)
    assert t["outages"][0]["lanes"][0]["state"] == r.UNAVAILABLE and t["together"][0]["same"]


def test_recovery_notice_ends_outage_before_notice_closes():
    """Notion 2026-10-23: 접속은 17분 만에 복구됐고 공지는 3시간 뒤에 닫혔다."""
    up = lambda st, m: {"status": st, "created_at": iso(T0 + m * 60)}
    x = raw("1", T0, T0 + 186 * 60)
    x["incident_updates"] = [up("resolved", 186), up("monitoring", 23), up("monitoring", 17), up("investigating", 0)]
    n = normalize(x)
    assert (n["ended"], n["closed"]) == (T0 + 17 * 60, T0 + 186 * 60)
    x["incident_updates"].insert(1, up("identified", 60))  # 다시 나빠짐
    assert normalize(x)["ended"] == T0 + 186 * 60


def test_drill_refuses_stale_hand_count(con):
    from planb.drill import summarize
    with pytest.raises(SystemExit):  # 답변이 바뀌면 다시 읽기 전까지 "0개"를 내보내지 않는다
        summarize([], SVC, con)


def test_refresh_keeps_old_when_week_is_incomplete():
    from planb.recommend import check
    old = {"week": "2026-12-27", "answers": 100}
    check(old, {"week": "2027-01-03", "answers": 95})
    for bad in ({"week": "2027-01-03", "answers": 40}, {"week": "2026-12-20", "answers": 100}):
        with pytest.raises(SystemExit):
            check(old, bad)


def test_refresh_does_not_mix_weeks():
    from planb.store import services
    from planb.recommend import summarize
    def r(week):
        return {"week_start": week, "question": {"slug": week, "text": "q"}, "responses": [
            {"status": "ok", "response_text": "Notion", "entities": [{"name": "Notion", "slug": "n"}]}]}
    out = summarize([r("2026-12-27"), r("2027-01-03")], services())
    assert (out["week"], out["answers"]) == ("2027-01-03", 1)


def test_every_drill_builds_and_matches_its_incident(tmp_path, monkeypatch):
    import json
    from planb import build
    monkeypatch.setattr(build, "DIST", tmp_path / "dist")
    build.main("https://example.com/")
    for s in json.loads((build.ROOT / "config" / "drills.json").read_text("utf-8")):
        page = (tmp_path / "dist" / s["path"] / "index.html").read_text("utf-8")
        assert "{{" not in page and "출처 GenRank.com" in page
        d = json.loads(page.split('id="data">')[1].split("</script>")[0])
        assert abs(d["notices"][0]["at"] - d["start"]) <= 1  # 번역해 둔 공지와 기록의 시각이 같다
        assert any(abs(n["at"] - d["eased"]) <= 1 for n in d["notices"])
        assert f"{(d['eased'] - d['start']) // 60}분" in s["title"]
    cc = (tmp_path / "dist" / "drill" / "claude-code" / "index.html").read_text("utf-8")
    assert '"Cursor": {"down": true' in cc and "08:39" in cc


def test_minor_overlap_is_not_called_down(con):
    from planb.build import drill_tools
    save(con, "a", [raw("1", T0, T0 + 3600)], T0 + 10 * DAY)
    save(con, "b", [raw("2", T0, T0 + 3600, "minor")], T0 + 10 * DAY)
    by = {"b": {**tool("b"), "name": "B"}}
    inc = con.execute("SELECT * FROM incidents WHERE service='a'").fetchone()
    rec = {"tools": {"a": {"answers": 4, "together": [{"id": "b", "slug": "b", "answers": 4}]}}}
    _, (b,) = drill_tools(con, by, {"id": "x", "tool": "a", "down": {}}, inc, rec, {})
    assert b["state"] == r.INCIDENT and not b["down"]  # 겹쳤지만 읽고 확인하지 않은 공지는 "멈췄다"고 하지 않는다
