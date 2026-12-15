// ShifaCare patient page. Vanilla JS; every piece of server/user text goes through textContent.
(() => {
  "use strict";

  const MAX_LEN = 500;
  const STEP_DELAY = 400;
  const UNAVAILABLE = "The assistant is unavailable right now. Please try again in a moment.";
  const EXAMPLES = ["Book Dr. Nadia tomorrow at 10", "Move my appointment to Friday", "Cancel my appointment"];
  const CARD_TITLES = { BOOK: "Book appointment", RESCHEDULE: "Reschedule appointment", CANCEL: "Cancel appointment" };
  const STATUS_LABELS = { CONFIRMED: "Confirmed", REJECTED: "Cancelled", PENDING: "" };
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
                  "September", "October", "November", "December"];
  const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

  const $ = (id) => document.getElementById(id);
  const log = $("log"), input = $("input"), sendBtn = $("send"), chips = $("chips"),
        counter = $("counter"), appts = $("appts");

  let busy = false;
  const liveCards = [];   // cards whose buttons are still usable: {setDone(label)}

  // ---------------------------------------------------------------- helpers
  function el(tag, className, text) {
    const e = document.createElement(tag);
    if (className) e.className = className;
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const spinner = () => el("span", "spinner");

  class AuthError extends Error {}

  async function api(path, options = {}) {
    let res;
    try {
      res = await fetch(path, {
        credentials: "same-origin",
        headers: options.body ? { "Content-Type": "application/json" } : {},
        ...options,
      });
    } catch (e) {
      throw new Error("network");
    }
    if (res.status === 401) {
      location.href = "/";
      throw new AuthError("401");
    }
    let data;
    try { data = await res.json(); } catch (e) { throw new Error("bad json"); }
    return { status: res.status, ok: res.ok, data };
  }
  const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body || {}) });

  // Parse "YYYY-MM-DDTHH:MM" as plain clinic-local text. No browser clock or time zone involved.
  function parseStart(start) {
    const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(String(start || ""));
    if (!m) return null;
    const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
    const weekday = WEEKDAYS[new Date(Date.UTC(y, mo - 1, d)).getUTCDay()]; // pure calendar maths
    return { dateFull: `${weekday} ${d} ${MONTHS[mo - 1]} ${y}`, time: `${m[4]}:${m[5]}`, sortKey: m[0] };
  }

  function scrollDown() { log.scrollTop = log.scrollHeight; }

  // ---------------------------------------------------------------- bubbles
  const BUBBLE = {
    user: "ml-auto bg-teal-600 text-white",
    assistant: "mr-auto bg-slate-100 text-slate-800",
    success: "mr-auto bg-emerald-50 text-emerald-900 border border-emerald-200",
    error: "mr-auto bg-red-50 text-red-800 border border-red-200",
  };

  function bubble(kind, text) {
    const row = el("div", "flex");
    const b = el("div", `max-w-[85%] rounded-2xl px-4 py-2 whitespace-pre-wrap break-words ${BUBBLE[kind]}`, text);
    row.appendChild(b);
    log.appendChild(row);
    updateChips();
    scrollDown();
    return b;
  }

  function resultBubble(ok, message, alternatives) {
    let text = message || "";
    if (alternatives && alternatives.length) text += "\n" + alternatives.map((a) => `• ${a}`).join("\n");
    return bubble(ok ? "success" : "error", text);
  }

  function errorBubble(message, retryText) {
    const b = bubble("error", "");
    b.appendChild(el("div", "", message));
    if (retryText !== undefined) {
      const btn = el("button",
        "mt-2 rounded-lg border border-red-300 bg-white px-3 py-1 text-sm text-red-700 hover:bg-red-100 " +
        "focus:outline-none focus-visible:ring-2 focus-visible:ring-red-400", "Try again");
      btn.type = "button";
      btn.addEventListener("click", () => {
        if (busy) return;
        b.parentElement.remove();
        send(retryText, { resend: true });
      });
      b.appendChild(btn);
    }
    scrollDown();
    return b;
  }

  function spinnerBubble(text) {
    const b = bubble("assistant", "");
    b.classList.add("flex", "items-center", "gap-2");
    const label = el("span", "text-slate-600", text);
    b.append(spinner(), label);
    return { box: b, setText: (t) => { label.textContent = t; scrollDown(); } };
  }

  // ---------------------------------------------------------------- confirmation card
  function renderCard(card, status) {
    const wrap = el("div", "mr-auto max-w-[85%] w-full sm:w-96 rounded-2xl border border-teal-200 bg-white shadow-sm p-4 space-y-2");
    wrap.appendChild(el("div", "font-semibold text-teal-800", CARD_TITLES[card.action] || "Confirm change"));
    if (card.doctor) wrap.appendChild(row("Doctor", card.doctor));
    if (card.old) {
      const r = row("Current", card.old);
      if (card.action === "RESCHEDULE") r.lastChild.classList.add("line-through", "text-slate-400");
      wrap.appendChild(r);
    }
    if (card.new) wrap.appendChild(row("New", card.new, "font-medium"));
    if (card.question) wrap.appendChild(el("p", "text-slate-700 pt-1", card.question));

    const footer = el("div", "flex items-center gap-2 pt-2");
    const yes = button("Confirm", "bg-emerald-600 text-white hover:bg-emerald-700 focus-visible:ring-emerald-500");
    const no = button("Cancel", "bg-slate-200 text-slate-800 hover:bg-slate-300 focus-visible:ring-slate-400");
    const note = el("span", "text-sm text-slate-500 flex items-center gap-2");
    footer.append(yes, no, note);
    wrap.appendChild(footer);

    const entry = {
      setDone(label) {
        yes.disabled = no.disabled = true;
        note.replaceChildren(document.createTextNode(label));
        const i = liveCards.indexOf(entry);
        if (i >= 0) liveCards.splice(i, 1);
      },
    };

    if (status && status !== "PENDING") {
      entry.setDone(STATUS_LABELS[status] || "Not active");
    } else {
      // A newer card replaces every older one.
      liveCards.slice().forEach((c) => c.setDone("Replaced by a newer request"));
      liveCards.push(entry);
      yes.addEventListener("click", () => decide(card, "confirm", yes, no, note, entry));
      no.addEventListener("click", () => decide(card, "cancel", yes, no, note, entry));
    }

    const holder = el("div", "flex");
    holder.appendChild(wrap);
    log.appendChild(holder);
    scrollDown();
  }

  function row(label, value, extra) {
    const r = el("div", "text-sm flex gap-2");
    r.append(el("span", "text-slate-500 w-16 flex-none", label), el("span", extra || "", value));
    return r;
  }

  function button(text, colors) {
    const b = el("button", `rounded-lg px-4 py-1.5 text-sm font-medium focus:outline-none focus-visible:ring-2 ` +
      `focus-visible:ring-offset-1 disabled:opacity-50 disabled:cursor-not-allowed ${colors}`, text);
    b.type = "button";
    return b;
  }

  async function decide(card, decision, yes, no, note, entry) {
    yes.disabled = no.disabled = true;
    note.replaceChildren(spinner());
    let res;
    try {
      res = await post("/api/confirm", { pending_id: card.pending_id, decision });
    } catch (e) {
      if (e instanceof AuthError) return;
      yes.disabled = no.disabled = false;          // nothing known to have happened: allow another try
      note.replaceChildren();
      errorBubble(UNAVAILABLE);
      return;
    }
    const d = res.data || {};
    if (!res.ok || d.message === undefined) {
      entry.setDone("Not completed");
      errorBubble((d && d.detail) ? String(d.detail) : UNAVAILABLE);
    } else {
      resultBubble(!!d.ok, d.message, d.alternatives);
      entry.setDone(d.ok ? (decision === "confirm" ? "Confirmed" : "Cancelled") : "Not completed");
    }
    loadAppointments();
  }

  // ---------------------------------------------------------------- sending
  function setBusy(on) {
    busy = on;
    input.disabled = sendBtn.disabled = on;
    chips.querySelectorAll("button").forEach((b) => { b.disabled = on; });
    if (!on) input.focus();
  }

  async function send(text, opts = {}) {
    text = (text || "").trim();
    if (!text || busy) return;
    if (text.length > MAX_LEN) text = text.slice(0, MAX_LEN);
    setBusy(true);
    if (!opts.resend) bubble("user", text);
    const sp = spinnerBubble("Understanding your request…");

    let res;
    try {
      res = await post("/api/chat", { message: text });
    } catch (e) {
      if (e instanceof AuthError) return;
      sp.box.parentElement.remove();
      errorBubble(UNAVAILABLE, text);
      setBusy(false);
      return;
    }
    const d = res.data || {};
    if (!res.ok || d.error || typeof d.reply !== "string") {
      sp.box.parentElement.remove();
      errorBubble(d.error || UNAVAILABLE, text);
      setBusy(false);
      return;
    }

    for (const step of d.steps || []) {
      await sleep(STEP_DELAY);
      sp.setText(step);
    }
    if ((d.steps || []).length) await sleep(STEP_DELAY);
    sp.box.parentElement.remove();

    if (Object.prototype.hasOwnProperty.call(d, "ok")) {
      // yes/no typed in chat answered the open card
      resultBubble(!!d.ok, d.reply);
      liveCards.slice().forEach((c) => c.setDone("Answered in chat"));
      loadAppointments();
    } else {
      bubble("assistant", d.reply);
      if (d.card) renderCard(d.card);
    }
    setBusy(false);
  }

  // ---------------------------------------------------------------- chips / input
  function updateChips() {
    const empty = log.children.length === 0;
    chips.classList.toggle("hidden", !empty);
  }

  function buildChips() {
    EXAMPLES.forEach((t) => {
      const c = el("button",
        "rounded-full border border-teal-200 bg-teal-50 px-3 py-1.5 text-sm text-teal-800 hover:bg-teal-100 " +
        "focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 disabled:opacity-50", t);
      c.type = "button";
      c.addEventListener("click", () => send(t));
      chips.appendChild(c);
    });
    updateChips();
  }

  function updateCounter() {
    counter.textContent = `${input.value.length}/${MAX_LEN}`;
    counter.classList.toggle("text-red-500", input.value.length >= MAX_LEN);
  }

  $("form").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = input.value;
    if (!text.trim() || busy) return;
    input.value = "";
    updateCounter();
    send(text);
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      $("form").requestSubmit();
    }
  });
  input.addEventListener("input", updateCounter);

  // ---------------------------------------------------------------- appointments
  async function loadAppointments() {
    appts.replaceChildren(el("div", "flex items-center gap-2 text-sm text-slate-500"));
    appts.firstChild.append(spinner(), document.createTextNode("Loading…"));
    let res;
    try {
      res = await api("/api/my-appointments");
      // Person A returns {"appointments": [...]}; a bare list is accepted too
      if (res.ok && res.data && Array.isArray(res.data.appointments)) res.data = res.data.appointments;
      if (!res.ok || !Array.isArray(res.data)) throw new Error("bad");
    } catch (e) {
      if (e instanceof AuthError) return;
      const line = el("div", "text-sm text-red-700 flex items-center gap-2", "Couldn't load your appointments.");
      const retry = el("button", "underline text-red-700 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-red-400", "Retry");
      retry.type = "button";
      retry.addEventListener("click", loadAppointments);
      line.appendChild(retry);
      appts.replaceChildren(line);
      return;
    }

    const list = res.data.map((a) => {
      const p = parseStart(a.start) || { dateFull: "", time: "", sortKey: "" };
      return { ...a, dateFull: a.date_full || p.dateFull,  // date only; a.full also has the time time: a.time || p.time, sortKey: p.sortKey };
    });
    list.sort((a, b) => (a.status === "BOOKED" ? 0 : 1) - (b.status === "BOOKED" ? 0 : 1)
                        || a.sortKey.localeCompare(b.sortKey));

    if (!list.length) {
      appts.replaceChildren(el("p", "text-slate-500", "No appointments yet"));
      return;
    }
    appts.replaceChildren(...list.map(apptCard));
  }

  function apptCard(a) {
    const booked = a.status === "BOOKED";
    const card = el("div", `rounded-xl border p-3 ${booked ? "border-slate-200" : "border-slate-100 bg-slate-50 text-slate-500"}`);
    const top = el("div", "flex items-start justify-between gap-2");
    const who = el("div");
    who.appendChild(el("div", "font-medium", a.doctor));
    if (a.speciality || a.specialty) who.appendChild(el("div", "text-sm text-slate-500", a.speciality || a.specialty));
    const badge = el("span", `text-xs font-medium rounded-full px-2 py-0.5 ${booked
      ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-600"}`, a.status);
    top.append(who, badge);
    card.appendChild(top);
    card.appendChild(el("div", "mt-2 text-sm", a.dateFull));
    card.appendChild(el("div", "text-sm font-medium", a.time));
    return card;
  }

  // ---------------------------------------------------------------- history
  async function loadHistory() {
    try {
      const res = await api("/api/chat/history");
      if (!res.ok || !Array.isArray(res.data)) throw new Error("bad");
      res.data.forEach((m) => {
        if (m.role === "user") bubble("user", m.content);
        else {
          if (m.content) bubble("assistant", m.content);
          if (m.card) renderCard(m.card, m.card_status);
        }
      });
    } catch (e) {
      if (e instanceof AuthError) return;
      // history is optional; start with an empty chat
    }
    updateChips();
    scrollDown();
  }

  // ---------------------------------------------------------------- start
  async function linkSharedCss() {
    try {
      const r = await fetch("/static/style.css", { method: "HEAD", credentials: "same-origin" });
      if (r.ok) {
        const link = document.createElement("link");
        link.rel = "stylesheet";
        link.href = "/static/style.css";
        document.head.appendChild(link);
      }
    } catch (e) { /* no shared stylesheet */ }
  }

  $("logout").addEventListener("click", async () => {
    try { await post("/api/logout"); } catch (e) { /* leave anyway */ }
    location.href = "/";
  });
  $("refresh").addEventListener("click", loadAppointments);

  async function start() {
    linkSharedCss();
    buildChips();
    updateCounter();
    let me;
    try {
      const res = await api("/api/me");
      me = res.data;
      if (!res.ok || !me || String(me.role).toUpperCase() !== "PATIENT") throw new Error("not patient");
    } catch (e) {
      location.href = "/";
      return;
    }
    $("hello").textContent = `Hi ${String(me.name || "").split(/\s+/)[0]}`;
    if (me.clinic_date) {
      const badge = $("clinic-date");
      badge.textContent = `Clinic date: ${me.clinic_date}`;
      badge.classList.remove("hidden");
    }
    await Promise.all([loadHistory(), loadAppointments()]);
    input.focus();
  }

  start();
})();
