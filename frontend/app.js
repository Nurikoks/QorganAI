/* QorganAI — веб-приложение (без сборки, готово к обёртке в Capacitor) */
(() => {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];

  // ---------------- состояние ----------------
  const store = {
    get(k, d) { try { const v = localStorage.getItem("qorgan." + k); return v ? JSON.parse(v) : d; } catch { return d; } },
    set(k, v) { try { localStorage.setItem("qorgan." + k, JSON.stringify(v)); } catch { /* приватный режим */ } },
  };
  const navLang = (navigator.language || "kk").slice(0, 2);
  const state = {
    lang: store.get("lang", navLang === "ru" ? "ru" : "kk"),
    view: "chat",
    areas: new Set(store.get("areas", [])),
    messages: store.get("messages", []), // {role, content, sources?, provider?, urgent?, error?}
    busy: false,
    abort: null,
  };
  const t = (k) => (I18N[state.lang] && I18N[state.lang][k]) ?? I18N.ru[k] ?? k;

  // ---------------- утилиты ----------------
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const money = (n) => new Intl.NumberFormat(state.lang === "kk" ? "kk-KZ" : "ru-RU", { maximumFractionDigits: 0 }).format(Math.round(n)) + " ₸";
  const fmtDate = (d) => d.toLocaleDateString(state.lang === "kk" ? "kk-KZ" : "ru-RU", { day: "numeric", month: "long", year: "numeric" });
  const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
  const addMonths = (d, n) => { const x = new Date(d); x.setMonth(x.getMonth() + n); return x; };
  const daysUntil = (d) => { const a = new Date(); a.setHours(0, 0, 0, 0); const b = new Date(d); b.setHours(0, 0, 0, 0); return Math.round((b - a) / 864e5); };
  function toast(msg) { const el = $("#toast"); el.textContent = msg; el.classList.add("show"); clearTimeout(toast.t); toast.t = setTimeout(() => el.classList.remove("show"), 2200); }

  // ---------------- мини-markdown (безопасный) ----------------
  function inline(s) {
    s = esc(s);
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/(^|[\s(])\*([^*\n]+)\*(?=[\s).,!?:;]|$)/g, "$1<em>$2</em>");
    s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
    // ссылки на статьи: [КоАП РК, ст. 811] / [ҚР ӘҚБтК, 811-бап]
    s = s.replace(/\[([^\]\[]{2,120}?(?:ст\.|стать|бап|Статья)[^\]\[]{0,60})\]/gi, (m, inner) => `<button class="cite" data-cite="${inner}">${inner}</button>`);
    return s;
  }
  function renderMd(src) {
    const lines = String(src).replace(/\r/g, "").split("\n");
    let html = "", list = null, para = [], code = null;
    const flushPara = () => { if (para.length) { html += `<p>${inline(para.join(" "))}</p>`; para = []; } };
    const flushList = () => { if (list) { html += `<${list.type}>${list.items.map((i) => `<li>${inline(i)}</li>`).join("")}</${list.type}>`; list = null; } };
    for (const raw of lines) {
      if (code !== null) {
        if (/^```/.test(raw.trim())) { html += `<pre>${esc(code.join("\n"))}</pre>`; code = null; } else code.push(raw);
        continue;
      }
      const line = raw.trim();
      if (/^```/.test(line)) { flushPara(); flushList(); code = []; continue; }
      if (!line) { flushPara(); flushList(); continue; }
      let m;
      if ((m = line.match(/^#{1,6}\s+(.*)$/))) { flushPara(); flushList(); html += `<h4>${inline(m[1])}</h4>`; continue; }
      if ((m = line.match(/^(?:[-*•])\s+(.*)$/))) { flushPara(); if (!list || list.type !== "ul") { flushList(); list = { type: "ul", items: [] }; } list.items.push(m[1]); continue; }
      if ((m = line.match(/^\d+[.)]\s+(.*)$/))) { flushPara(); if (!list || list.type !== "ol") { flushList(); list = { type: "ol", items: [] }; } list.items.push(m[1]); continue; }
      if (/^(---|\*\*\*)$/.test(line)) { flushPara(); flushList(); continue; }
      flushList(); para.push(line);
    }
    if (code !== null) html += `<pre>${esc(code.join("\n"))}</pre>`;
    flushPara(); flushList();
    return html;
  }

  // ---------------- i18n ----------------
  function applyI18n() {
    document.documentElement.lang = state.lang;
    $$("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
    $$("[data-i18n-ph]").forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
    $$(".lang-switch button").forEach((b) => b.classList.toggle("active", b.dataset.lang === state.lang));
    renderAreas(); renderExamples(); renderFilter(); renderMessages(); renderCodes(); renderSos(); renderSupport();
    window.Docs?.render(); window.Trainer?.render();
    calcAlimony(); calcFine(); calcLabor();
  }

  // ---------------- навигация ----------------
  function go(view) {
    state.view = view;
    $$(".view").forEach((v) => { v.hidden = v.id !== "view-" + view; });
    $$(".tab").forEach((b) => b.classList.toggle("active", b.dataset.go === view));
    if (view === "chat") setTimeout(() => $("#input").focus(), 50);
  }

  // ---------------- сферы права ----------------
  const AREA_ORDER = ["family", "labor", "criminal", "administrative", "civil", "business", "criminal_process", "civil_process", "administrative_process", "constitution"];
  function renderAreas() {
    $("#areaGrid").innerHTML = AREA_ORDER.map((a) =>
      `<button class="area-card ${state.areas.has(a) ? "on" : ""}" data-area="${a}"><span class="em">${AREA_ICONS[a]}</span>${esc(t("area_" + a))}</button>`).join("");
  }
  function renderFilter() {
    const row = $("#filterRow");
    if (!state.areas.size) { row.hidden = true; return; }
    row.hidden = false;
    row.innerHTML = `<span>${esc(t("filter_on"))}</span>` + [...state.areas].map((a) => `<span class="tag">${esc(t("area_" + a))}</span>`).join("") +
      `<button type="button" class="link-btn" id="clearFilter">× ${esc(t("filter_clear"))}</button>`;
  }
  function toggleArea(a) {
    state.areas.has(a) ? state.areas.delete(a) : state.areas.add(a);
    store.set("areas", [...state.areas]);
    renderAreas(); renderFilter();
  }
  function renderExamples() {
    $("#examples").innerHTML = t("examples").map((q) => `<button class="example">${esc(q)}</button>`).join("");
  }

  // ---------------- чат ----------------
  const saveChat = () => store.set("messages", state.messages.slice(-30).map(({ role, content, sources, provider, urgent }) => ({ role, content, sources, provider, urgent })));

  function messageHtml(m, i) {
    if (m.role === "user") return `<div class="msg user"><div class="bubble">${esc(m.content)}</div></div>`;
    const pending = m.pending && !m.content;
    const sources = (m.sources || []);
    return `<div class="msg bot" data-i="${i}"><div class="bubble">
      <div class="bot-head"><span class="dot">Q</span>QorganAI</div>
      ${m.urgent ? `<div class="urgent">🚨 ${esc(state.lang === "kk" ? "Қауіп төнсе — бірден 112 немесе 102 нөміріне хабарласыңыз." : "Если есть угроза — сразу звоните 112 или 102.")}</div>` : ""}
      ${pending ? `<div class="status"><span class="spinner"></span>${esc(m.status || t("thinking"))}</div>` : `<div class="md">${renderMd(m.content)}</div>`}
      ${m.error ? `<div class="urgent">${esc(m.error)}</div>` : ""}
      ${sources.length ? `<details class="sources" ${m.pending ? "" : ""}><summary>📚 ${esc(t("sources"))} (${sources.length})</summary><div class="src-list">
        ${sources.map((s, j) => `<button class="src" data-src="${i}:${j}"><b>${esc(s.label)}</b><span>${esc(s.title || "")}</span></button>`).join("")}
      </div></details>` : ""}
      ${!m.pending && m.content ? `<div class="bot-actions"><button class="chip-btn" data-copy="${i}">⧉ ${esc(t("copy"))}</button>
        ${m.provider ? `<span class="provider">${esc(t("via"))}: ${esc(m.provider === "gemini" ? "Gemini" : "Gemma 4 (local)")}</span>` : ""}</div>` : ""}
    </div></div>`;
  }
  function renderMessages() {
    $("#welcome").hidden = state.messages.length > 0;
    $("#messages").innerHTML = state.messages.map(messageHtml).join("");
  }
  function updateLast() {
    const i = state.messages.length - 1;
    const el = $(`#messages .msg[data-i="${i}"]`);
    const html = messageHtml(state.messages[i], i);
    if (el) el.outerHTML = html; else $("#messages").insertAdjacentHTML("beforeend", html);
  }
  const scrollDown = () => { const s = $("#chatScroll"); s.scrollTop = s.scrollHeight; };
  function setBusy(b) {
    state.busy = b;
    const btn = $("#sendBtn");
    btn.classList.toggle("stop", b);
    btn.innerHTML = b ? '<svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/></svg>'
      : '<svg viewBox="0 0 24 24"><path d="M4 12 20 4l-6.5 16-2.2-6.3L4 12Z" fill="currentColor"/></svg>';
    btn.setAttribute("aria-label", b ? t("stop") : "Send");
  }

  async function send(text) {
    text = (text || "").trim();
    if (!text || state.busy) return;
    go("chat");
    state.messages.push({ role: "user", content: text });
    const bot = { role: "assistant", content: "", pending: true, sources: [] };
    state.messages.push(bot);
    renderMessages(); scrollDown(); setBusy(true);
    $("#input").value = ""; autoGrow();

    const history = state.messages.filter((m) => !m.pending && !m.error && m.content).slice(-10).map(({ role, content }) => ({ role, content }));
    state.abort = new AbortController();
    let frame = 0;
    const repaint = () => { if (!frame) frame = requestAnimationFrame(() => { frame = 0; updateLast(); scrollDown(); }); };
    try {
      const resp = await fetch("/api/chat", {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: state.abort.signal,
        body: JSON.stringify({ messages: history, ui_lang: state.lang, areas: [...state.areas] }),
      });
      if (!resp.ok || !resp.body) throw new Error("HTTP " + resp.status);
      const reader = resp.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf("\n\n")) >= 0) {
          const chunk = buf.slice(0, idx); buf = buf.slice(idx + 2);
          const ev = (chunk.match(/^event: (.*)$/m) || [])[1];
          const dataLine = (chunk.match(/^data: (.*)$/m) || [])[1];
          if (!ev || !dataLine) continue;
          const data = JSON.parse(dataLine);
          if (ev === "meta") {
            bot.sources = data.sources || []; bot.urgent = data.urgent;
            bot.status = `${t("found_n")}: ${bot.sources.length}…`;
            repaint();
          } else if (ev === "delta") {
            bot.content += data.text; bot.pending = true; repaint();
          } else if (ev === "error") {
            bot.error = `${t("err_llm")}: ${data.message}`;
          } else if (ev === "done") {
            bot.provider = data.provider;
          }
        }
      }
    } catch (err) {
      if (err.name !== "AbortError") bot.error = t("err_net");
    } finally {
      bot.pending = false; state.abort = null;
      if (!bot.content && !bot.error) bot.error = t("err_llm");
      setBusy(false); updateLast(); scrollDown(); saveChat();
    }
  }

  function autoGrow() { const ta = $("#input"); ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 180) + "px"; }

  // ---------------- статьи ----------------
  function openArticle(s) {
    $("#articleTitle").textContent = `${s.label}. ${s.title || ""}`;
    $("#articleBody").textContent = s.text;
    $("#articleLink").href = s.url;
    $("#articleDialog").showModal();
  }
  function findCite(msgIndex, citeText) {
    const m = state.messages[msgIndex];
    if (!m || !m.sources) return null;
    const num = (citeText.match(/(\d+(?:-\d+)*)/g) || []).pop();
    return m.sources.find((s) => s.article === num) || null;
  }

  // ---------------- голосовой ввод ----------------
  function setupMic() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const btn = $("#micBtn");
    if (!SR) { btn.hidden = true; return; }
    let rec = null;
    btn.addEventListener("click", () => {
      if (rec) { rec.stop(); return; }
      rec = new SR();
      rec.lang = state.lang === "kk" ? "kk-KZ" : "ru-RU";
      rec.interimResults = true;
      const base = $("#input").value;
      rec.onresult = (e) => { $("#input").value = (base + " " + [...e.results].map((r) => r[0].transcript).join(" ")).trim(); autoGrow(); };
      rec.onend = () => { rec = null; btn.classList.remove("rec"); };
      rec.onerror = () => { rec = null; btn.classList.remove("rec"); };
      btn.classList.add("rec"); rec.start();
    });
  }

  // ---------------- калькуляторы ----------------
  function stat(label, value, cls = "", note = "") {
    return `<div class="stat ${cls}"><small>${esc(label)}</small><b>${esc(value)}</b>${note ? `<em>${esc(note)}</em>` : ""}</div>`;
  }
  function deadlineNote(d) {
    const n = daysUntil(d);
    return n < 0 ? t("expired") : n === 0 ? t("today") : `${n} ${t("days_left")}`;
  }
  function calcAlimony() {
    const inc = parseFloat($("#alIncome").value);
    const kids = $("#alKids").value;
    const share = { 1: [1, 4], 2: [1, 3], 3: [1, 2] }[kids];
    if (!inc || inc <= 0) { $("#alResult").innerHTML = ""; return; }
    const m = inc * share[0] / share[1];
    $("#alResult").innerHTML = stat(t("alim_share"), `${share[0]}/${share[1]}`) + stat(t("alim_month"), money(m), "good") + stat(t("alim_year"), money(m * 12));
  }
  function calcFine() {
    const mrp = parseFloat($("#fnMrp").value), val = parseFloat($("#fnMrpVal").value);
    const ds = $("#fnDate").value;
    let html = "";
    if (mrp > 0 && val > 0) html += stat(t("fine_full"), money(mrp * val)) + stat(t("fine_half"), money(mrp * val / 2), "good");
    if (ds) {
      const d = new Date(ds + "T00:00:00");
      const half = addDays(d, 7), appeal = addDays(d, 10);
      html += stat(t("fine_half_until"), fmtDate(half), daysUntil(half) < 0 ? "bad" : "good", deadlineNote(half));
      html += stat(t("fine_appeal"), fmtDate(appeal), daysUntil(appeal) < 0 ? "bad" : "", deadlineNote(appeal));
    }
    $("#fnResult").innerHTML = html;
  }
  function calcLabor() {
    const ds = $("#lbDate").value;
    if (!ds) { $("#lbResult").innerHTML = ""; return; }
    const d = new Date(ds + "T00:00:00");
    const a = addMonths(d, 1), b = addMonths(d, 12);
    $("#lbResult").innerHTML = stat(t("labor_reinst"), fmtDate(a), daysUntil(a) < 0 ? "bad" : "good", deadlineNote(a)) +
      stat(t("labor_other"), fmtDate(b), daysUntil(b) < 0 ? "bad" : "", deadlineNote(b));
  }

  // ---------------- плашка «Шұғыл көмек» ----------------
  const SUP_ICONS = {
    heart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 14c1.5-1.5 3-3.2 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.8 0-3 .5-4.5 2-1.5-1.5-2.7-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4 3 5.5l7 7Z"/><path d="M3.2 12H9l1-2 2 4 1-2h7.8"/></svg>',
    shield: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/></svg>',
    life: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="4"/><path d="m4.9 4.9 4.3 4.3M14.8 14.8l4.3 4.3M14.8 9.2l4.3-4.3M4.9 19.1l4.3-4.3"/></svg>',
    phone: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2Z"/><path d="M14.5 2a8 8 0 0 1 7.5 7.5M14.5 6a4 4 0 0 1 3.5 3.5"/></svg>',
  };
  function renderSupport() {
    const html = `<div class="sup-left">
        <span class="sup-pill">${SUP_ICONS.phone}${esc(t("sup_pill"))}</span>
        <h2>${esc(t("sup_title"))}</h2>
        <p>${esc(t("sup_sub"))}</p>
      </div>
      <div class="sup-cards">${t("sup_cards").map(([n, title, sub, ic]) => `<a class="sup-card" href="tel:${n}">
        <span class="sup-num">${n}</span><span class="sup-ic ${ic}">${SUP_ICONS[ic]}</span>
        <b>${esc(title)}</b><small>${esc(sub)}</small></a>`).join("")}</div>`;
    document.querySelectorAll("[data-support]").forEach((el) => { el.innerHTML = html; });
  }

  // ---------------- кодексы ----------------
  function renderCodes() {
    $("#codeList").innerHTML = CODES.map((c) => `<a class="code-item" href="https://adilet.zan.kz/${state.lang === "kk" ? "kaz" : "rus"}/docs/${c.ngr}" target="_blank" rel="noopener noreferrer">
      <span class="em">${AREA_ICONS[c.area]}</span><span>${esc(c[state.lang])}</span></a>`).join("");
  }
  let lawHits = [];
  async function searchLaws(q) {
    const box = $("#lawResults");
    box.innerHTML = `<div class="status"><span class="spinner"></span>${esc(t("thinking"))}</div>`;
    try {
      const r = await fetch("/api/search", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query: q, lang: state.lang, k: 8 }) });
      if (!r.ok) throw new Error();
      lawHits = (await r.json()).sources;
      box.innerHTML = lawHits.length ? lawHits.map((s, i) => `<button class="law-hit" data-hit="${i}"><b>${esc(s.label)}</b> · ${esc(s.title || "")}<p>${esc(s.text.slice(0, 320))}</p></button>`).join("")
        : `<p class="muted">${esc(t("no_results"))}</p>`;
    } catch { box.innerHTML = `<p class="muted">${esc(t("err_net"))}</p>`; }
  }

  // ---------------- SOS ----------------
  function renderSos() {
    $("#sosList").innerHTML = t("sos").map(([n, label]) => `<a class="sos-item" href="tel:${n}"><b>${n}</b><span>${esc(label)}</span></a>`).join("");
  }

  // ---------------- события ----------------
  document.addEventListener("click", (e) => {
    const el = e.target.closest("button, a");
    if (!el) return;
    if (el.dataset.go) return go(el.dataset.go);
    if (el.dataset.lang) { state.lang = el.dataset.lang; store.set("lang", state.lang); return applyI18n(); }
    if (el.dataset.area) return toggleArea(el.dataset.area);
    if (el.id === "clearFilter") { state.areas.clear(); store.set("areas", []); renderAreas(); renderFilter(); return; }
    if (el.classList.contains("example")) return send(el.textContent);
    if (el.dataset.src) { const [i, j] = el.dataset.src.split(":").map(Number); return openArticle(state.messages[i].sources[j]); }
    if (el.dataset.cite) {
      const i = Number(el.closest(".msg").dataset.i);
      const s = findCite(i, el.dataset.cite);
      if (s) openArticle(s); else toast(el.dataset.cite);
      return;
    }
    if (el.dataset.copy) {
      navigator.clipboard?.writeText(state.messages[Number(el.dataset.copy)].content).then(() => toast(t("copied")));
      return;
    }
    if (el.dataset.hit) return openArticle(lawHits[Number(el.dataset.hit)]);
    if (el.id === "sosBtn") return $("#sosDialog").showModal();
    if (el.hasAttribute("data-close")) return el.closest("dialog").close();
    if (el.id === "clearBtn") { if (state.abort) state.abort.abort(); state.messages = []; saveChat(); renderMessages(); return; }
  });
  $$("dialog").forEach((d) => d.addEventListener("click", (e) => { if (e.target === d) d.close(); }));

  $("#composer").addEventListener("submit", (e) => {
    e.preventDefault();
    if (state.busy) { state.abort?.abort(); return; }
    send($("#input").value);
  });
  $("#input").addEventListener("input", autoGrow);
  $("#input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#composer").requestSubmit(); }
  });
  ["alIncome", "alKids"].forEach((id) => $("#" + id).addEventListener("input", calcAlimony));
  ["fnMrp", "fnMrpVal", "fnDate"].forEach((id) => $("#" + id).addEventListener("input", calcFine));
  $("#lbDate").addEventListener("input", calcLabor);
  $("#lawSearch").addEventListener("submit", (e) => { e.preventDefault(); searchLaws($("#lawQuery").value.trim()); });

  // ---------------- API для модулей docs.js / trainer.js ----------------
  window.Q = { t, esc, toast, go, send, openArticle, lang: () => state.lang };

  // ---------------- старт ----------------
  setupMic();
  applyI18n();
  go("chat");
  scrollDown();
  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
})();
