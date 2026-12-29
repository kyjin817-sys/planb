(() => {
  const data = JSON.parse(document.getElementById("data").textContent);
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const span = (sec) => {
    const m = Math.max(1, Math.round(sec / 60)), h = Math.floor(m / 60);
    return [h && `${h}시간`, m % 60 && `${m % 60}분`].filter(Boolean).join(" ");
  };
  const root = document.body.dataset.root;
  const tool = () => data.tools.find((t) => t.id === $("tool").value);

  function bar(rail, cls, from, to, total) {
    const s = el("span", `seg ${cls}`);
    s.style.left = `${(from / total) * 100}%`;
    s.style.width = `${((to - from) / total) * 100}%`;
    rail.append(s);
  }

  function lane(name, note, cls) {
    const row = el("div", `lane ${cls || ""}`), who = el("div"), rail = el("div", "rail");
    who.append(el("b", "", name), el("small", "", note));
    row.append(who, rail);
    return [row, rail];
  }

  function draw() {
    const t = tool(), o = t.outages[$("outage").value], due = $("hours").value * 3600;
    const total = Math.max(o.sec, due) * 1.08, map = $("map");
    const long = t.outages.filter((x) => x.sec > due).length;
    $("verdict").textContent = long
      ? `${t.name}의 주요 장애 공지 ${t.outages.length}건 중 ${long}건은 ${$("hours").value}시간 안에 끝나지 않았습니다.`
      : `${t.name}의 주요 장애 공지 ${t.outages.length}건은 모두 ${$("hours").value}시간 안에 끝났습니다.`;
    $("excluded").textContent = t.excluded
      ? `시작이나 끝이 불분명하거나 72시간 넘게 열려 있던 공지 ${t.excluded}건은 이 계산에서 뺐습니다.` : "";
    map.replaceChildren();

    const axis = el("div", "axis"), scale = el("div", "rail");
    axis.append(el("div"), scale);
    const mark = (text, at, cls) => {
      const s = el("span", cls, text), pct = (at / total) * 100;
      if (pct > 50) s.style.right = `${100 - pct}%`; else s.style.left = `${pct}%`;
      scale.append(s);
    };
    mark("장애 시작", 0);
    mark(`복구 ${span(o.sec)}`, o.sec, "up");
    mark("내 마감", due);
    map.append(axis);

    const finish = (rail) => {
      const d = el("span", "due");
      d.style.left = `${(due / total) * 100}%`;
      rail.append(d);
    };
    const [mine, myRail] = lane(t.name, o.sec > due ? "마감까지 복구되지 않음" : `마감 ${span(due - o.sec)} 전 복구`, "mine");
    bar(myRail, "after", o.sec, total, total);
    bar(myRail, "incident", 0, o.sec, total);
    finish(myRail);
    map.append(mine);

    t.together.forEach((c, i) => {
      const l = o.lanes[i];
      const notes = [data.labels[l.state]];
      if (c.same) notes.push("같은 회사 제품");
      const [row, rail] = lane(c.name, `${notes.join(", ")}. AI 답변 ${c.answers}개에 함께 나옴`);
      if (l.notice) row.title = l.notice;
      bar(rail, "after", o.sec, total, total);
      bar(rail, l.state === "incident" ? "no_notice" : l.state, 0, o.sec, total);
      l.cuts.forEach(([a, b]) => bar(rail, "incident", a, b, total));
      finish(rail);
      if (c.warn) row.firstChild.append(el("small", "", c.warn));
      map.append(row);
    });
  }

  function choose() {
    const t = tool();
    $("outage").replaceChildren(...t.outages.map((o, i) => {
      const n = el("option", "", `${o.when.slice(0, 10)} ${span(o.sec)}, ${o.name}`);
      n.value = i;
      return n;
    }));
    const worst = t.outages.map((o, i) => [o.impact === "critical", o.sec, i]).sort((a, b) => b[0] - a[0] || b[1] - a[1])[0];
    $("outage").value = worst[2];
    draw();
  }

  $("tool").addEventListener("change", () => { location.href = `${root}t/${$("tool").value}/?h=${$("hours").value}`; });
  $("hours").addEventListener("change", draw);
  $("outage").addEventListener("change", draw);
  const h = new URLSearchParams(location.search).get("h");
  if (["1", "3", "6", "12"].includes(h)) $("hours").value = h;
  $("form").hidden = $("replay").hidden = false;
  choose();
})();
