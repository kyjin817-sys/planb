(() => {
  const d = JSON.parse(document.getElementById("data").textContent);
  const $ = (id) => document.getElementById(id);
  // 시험할 때만 ?play=초 로 재생 길이를 줄인다.
  const REAL = d.eased - d.start, PLAY = Math.max(3, Number(new URLSearchParams(location.search).get("play")) || 66), SPEED = REAL / PLAY;
  const NAMES = { t1: "사본 열기", t2: "조원에게 알리기", t3: "옮겨 쓸 곳" };
  const TODO = {
    t1: ["노션에서 발표 자료를 열고 오른쪽 위 더보기(•••) 메뉴의 ‘내보내기’로 PDF를 받아 두세요.", "받은 PDF를 휴대폰과 메신저 두 곳에 두세요."],
    t2: ["조원 모두가 있는 메신저 방을 하나 정하고 고정해 두세요."],
    t3: ["문서를 옮겨 쓸 도구에 미리 로그인하고, 빈 문서를 조원과 공유해 두세요."],
  };
  let real = 0, last = 0, paused = false, timer = 0, log = {}, said = -1;

  const at = (sec) => {
    const t = new Date((d.start + sec + 32400) * 1000);
    return `${String(t.getUTCHours()).padStart(2, "0")}:${String(t.getUTCMinutes()).padStart(2, "0")}`;
  };
  const phase = (p) => {
    document.body.dataset.phase = p;
    document.querySelector("meta[name=theme-color]").content = p === "down" ? "#ffcb05" : "#ffffff";
  };

  function tick() {
    const now = performance.now();
    if (!paused) real = Math.min(REAL, real + ((now - last) / 1000) * SPEED);
    last = now;
    $("clock").textContent = at(real);
    $("bar").style.width = `${(real / REAL) * 100}%`;
    const i = d.notices.filter((n) => n.at - d.start <= real).length - 1;
    if (i !== said) { said = i; $("news").textContent = `노션 공지: ${d.notices[i].ko}`; }
    if (real >= REAL || Object.keys(log).length === 3) finish();
  }

  function start() {
    real = 0; log = {}; said = -1; paused = false; last = performance.now();
    for (const id of Object.keys(NAMES)) { $(id).className = ""; $(id).querySelector(".done").textContent = ""; }
    $("file").value = "";
    $("pause").textContent = "시계 멈추고 천천히 하기";
    phase("down");
    $("intro").hidden = $("start").hidden = $("result").hidden = true;
    $("board").hidden = $("tasks").hidden = $("slow").hidden = $("blank").hidden = $("paper").hidden = false;
    $("line").contentEditable = "false";
    if (navigator.vibrate) navigator.vibrate([200, 100, 200]);
    scrollTo(0, 0);
    tick();
    timer = setInterval(tick, 200);
  }

  function mark(id, ok, text) {
    if (log[id] || document.body.dataset.phase !== "down") return;
    log[id] = { ok, text, at: at(real) };
    $(id).className = ok ? "ok" : "no";
    $(id).querySelector(".done").textContent = `${at(real)} ${text}`;
  }

  function age(ms) {
    const days = Math.floor((Date.now() - ms) / 864e5);
    if (days < 1) return "오늘 저장한 파일입니다.";
    return `${days}일 전에 저장한 파일입니다. 그 뒤에 고친 내용은 들어 있지 않습니다.`;
  }

  function finish() {
    clearInterval(timer);
    const ok = Object.keys(NAMES).filter((k) => log[k] && log[k].ok), miss = Object.keys(NAMES).filter((k) => !ok.includes(k));
    phase("end");
    $("board").hidden = $("tasks").hidden = $("slow").hidden = $("blank").hidden = true;
    $("result").hidden = false;
    $("line").contentEditable = "true";
    $("score").textContent = ok.length === 3 ? "노션 없이도 제출할 수 있습니다" : ok.length ? `3개 중 ${ok.length}개만 준비돼 있었습니다` : "노션이 돌아오기만 기다려야 했습니다";
    $("detail").textContent = ok.length === 3
      ? `그날 노션은 12시 54분에 돌아왔습니다. 당신은 ${log[ok.reduce((a, b) => (log[a].at > log[b].at ? a : b))].at}에 준비를 마쳤습니다.`
      : "그날은 16분 만에 돌아왔습니다. 다음에도 그럴지는 아무도 모릅니다.";
    $("log").replaceChildren(...Object.keys(NAMES).map((k) => {
      const li = document.createElement("li"), b = document.createElement("b"), s = document.createElement("span");
      li.className = log[k] && log[k].ok ? "" : "no";
      b.textContent = log[k] ? log[k].at : "못 함";
      s.textContent = `${NAMES[k]}: ${log[k] ? log[k].text : "노션이 돌아올 때까지 하지 못했습니다."}`;
      li.append(b, s);
      return li;
    }));
    const box = $("todo");
    box.replaceChildren();
    if (miss.length) {
      const h = document.createElement("h3"), ul = document.createElement("ul");
      h.textContent = "오늘 밤에 할 일";
      miss.flatMap((k) => TODO[k]).forEach((t) => { const li = document.createElement("li"); li.textContent = t; ul.append(li); });
      box.append(h, ul);
      if (miss.includes("t1")) {
        const p = document.createElement("p"), a = document.createElement("a");
        a.href = "https://www.notion.com/help/export-your-content"; a.textContent = "노션 공식 내보내기 안내";
        p.append(a); box.append(p);
      }
    }
    $("share").dataset.r = Object.keys(NAMES).map((k) => (ok.includes(k) ? 1 : 0)).join("");
    $("shared").textContent = $("caled").textContent = "";
    scrollTo(0, 0);
    $("score").focus({ preventScroll: true });
  }

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch { return false; }
  }
  const home = () => location.origin + location.pathname;

  $("start").onclick = $("again").onclick = start;
  $("file").onchange = (e) => { const f = e.target.files[0]; if (f) mark("t1", true, `${f.name}. ${age(f.lastModified)}`); };
  $("tell").onclick = async () => {
    const ok = await copy("노션이 안 열려요. 발표 자료 사본 있는 사람? (플랜B 훈련 중)");
    mark("t2", true, ok ? "메시지를 복사했습니다. 붙여 넣을 방이 있나요?" : "복사가 막힌 브라우저입니다. 직접 적어 보내세요.");
  };
  document.querySelectorAll("[data-tool]").forEach((b) => { b.onclick = () => mark("t3", true, `${b.dataset.tool}. 로그인할 수 있다고 답했습니다.`); });
  const NO = { t1: "이 기기에 사본이 없습니다.", t2: "바로 연락할 곳이 없습니다.", t3: "로그인할 수 있는 다른 도구가 없습니다." };
  document.querySelectorAll("[data-miss]").forEach((b) => { b.onclick = () => mark(b.dataset.miss, false, NO[b.dataset.miss]); });
  $("pause").onclick = () => { paused = !paused; $("pause").textContent = paused ? "시계 다시 움직이기" : "시계 멈추고 천천히 하기"; };

  $("share").onclick = async () => {
    const r = $("share").dataset.r, n = [...r].filter((x) => x === "1").length;
    const url = `${home()}?r=${r}`, text = `노션이 16분 멈췄을 때, 나는 3개 중 ${n}개를 해냈어요. 우리 조 사본은 누가 갖고 있죠?`;
    if (navigator.share) {
      try { await navigator.share({ title: "제출 16분 전, 노션이 안 열립니다", text, url }); $("shared").textContent = "훈련을 보냈습니다."; return; }
      catch (e) { if (e.name === "AbortError") return; }
    }
    $("shared").textContent = (await copy(`${text} ${url}`)) ? "주소를 복사했습니다. 조원 방에 붙여 넣으세요." : `이 주소를 보내세요: ${url}`;
  };

  $("cal").onsubmit = (e) => {
    e.preventDefault();
    const due = new Date($("due").value), when = new Date(due - 864e5), z = (t) => t.toISOString().replace(/[-:]|\.\d{3}/g, "");
    if (when < new Date()) { $("caled").textContent = "제출까지 하루가 남지 않았습니다. 지금 사본을 받아 두세요."; return; }
    const ics = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//planb//drill//KO", "BEGIN:VEVENT", `UID:${Date.now()}@planb`, `DTSTAMP:${z(new Date())}`,
      `DTSTART:${z(when)}`, `DTEND:${z(new Date(+when + 9e5))}`, "SUMMARY:발표 자료 사본 받아 두기", `DESCRIPTION:노션에서 PDF로 내보내고 훈련을 한 번 더: ${home()}`,
      "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:발표 자료 사본 받아 두기", "TRIGGER:PT0S", "END:VALARM", "END:VEVENT", "END:VCALENDAR"].join("\r\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([ics], { type: "text/calendar" })); a.download = "planb.ics"; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    $("caled").textContent = "달력 파일을 받았습니다. 열어서 추가하세요.";
  };

  async function live() {
    const box = $("live"), link = () => { const a = document.createElement("a"); a.href = "https://www.notion-status.com"; a.textContent = "노션 상태 페이지"; return a; };
    $("reload").hidden = true;
    box.textContent = "노션 상태 페이지를 확인하는 중입니다.";
    const slow = setTimeout(() => { box.textContent = "응답이 느립니다. 조금 더 기다리고 있습니다."; }, 3000);
    const stop = new AbortController(), cut = setTimeout(() => stop.abort(), 9000);
    try {
      const res = await fetch("https://www.notion-status.com/api/v2/incidents.json", { signal: stop.signal });
      if (!res.ok) throw new Error(res.status);
      const list = (await res.json()).incidents;
      if (!Array.isArray(list) || !list.length) box.replaceChildren("받은 공지가 비어 있습니다. 직접 확인하세요. ", link());
      else {
        const open = list.filter((i) => !["resolved", "postmortem", "completed"].includes(i.status));
        box.replaceChildren(open.length ? `지금 열려 있는 공지가 ${open.length}건 있습니다: ${open[0].name} ` : "지금 열려 있는 장애 공지는 없습니다. 공지가 늦게 올라올 수도 있습니다. ", link());
      }
    } catch {
      box.replaceChildren("상태 페이지에서 답을 받지 못했습니다. 직접 확인하세요. ", link());
      $("reload").hidden = false;
    }
    clearTimeout(slow); clearTimeout(cut);
  }
  $("reload").onclick = live;

  const r = new URLSearchParams(location.search).get("r");
  if (/^[01]{3}$/.test(r || "")) {
    $("invite").textContent = `조원은 3개 중 ${[...r].filter((x) => x === "1").length}개를 해냈습니다. 이제 당신 차례입니다.`;
    $("invite").hidden = false;
  }
  $("start").hidden = false;
  live();
})();
