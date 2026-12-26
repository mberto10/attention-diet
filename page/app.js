"use strict";
{
// The page around the plugin: it opens Python, asks Claude what Python needs, keeps the files, and holds the conversation.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const began = performance.now(), log = [], opened = new Date().toISOString();
let journal = null;  // the test log of this visit: steps, times and counts, no story and nothing the reader wrote
const root = document.getElementById("attention-host").attachShadow({ mode: "open" });
root.append(document.getElementById("shell").content.cloneNode(true));
const $ = id => root.getElementById(id);
const el = (tag, text, cls) => { const node = document.createElement(tag); if (text != null) node.textContent = text; if (cls) node.className = cls; return node; };
const seconds = from => ((performance.now() - from) / 1000).toFixed(1) + " s";
function note(what, from) {
  const line = seconds(began) + "  " + what + (from ? "  (" + seconds(from) + ")" : "");
  log.push(line);
  $("log").append(line + "\n");
  clearTimeout(note.timer);
  note.timer = setTimeout(() => { if (journal) journal.set({ at: opened, agent: navigator.userAgent, lines: log.slice(-400) }).catch(() => {}); }, 1500);
}
addEventListener("securitypolicyviolation", e => note("blocked by the page's limits: " + e.violatedDirective + " " + e.blockedURI));
const realFetch = window.fetch.bind(window);
const use = name => window.claude?.use ? Promise.race([window.claude.use(name).catch(() => null), new Promise(done => setTimeout(done, 15000, null))]) : Promise.resolve(null);

// ---- Python with the plugin's own files
let host, engineStopped;
// A page may load scripts from there, but data only from its own files: Python's three data files are kept beside it.
async function ownPython(url) {
  const name = String(url.url || url).slice(PYODIDE.length), answer = await realFetch("python/" + name).catch(error => error);
  if (!answer.ok) { const error = new Error("Python's file " + name + " could not be read (" + (answer.status || answer.message) + ")"); engineStopped(error); throw error; }
  return name.endsWith(".wasm") ? new Response(answer.body, { headers: { "Content-Type": "application/wasm" } }) : answer;
}
const engine = Promise.race([new Promise((_, stop) => { engineStopped = stop; setTimeout(stop, 120000, new Error("Python did not open within two minutes. Reload the page to try again.")); }), (async () => {
  let from = performance.now();
  const files = Promise.all(["plugin.json", "host.py", "shelf.py"].map(async name => {
    const answer = await realFetch(name);
    if (!answer.ok) throw new Error(name + " answered " + answer.status);
    return answer.text();
  }));
  await new Promise((done, failed) => {
    const script = document.createElement("script");
    script.src = PYODIDE + "pyodide.js";
    script.onload = done;
    script.onerror = () => failed(new Error("Python could not be loaded"));
    document.head.append(script);
  });
  const py = await window.loadPyodide({ indexURL: PYODIDE });
  note("Python opened", from);
  from = performance.now();
  const [plugin, code, shelfCode] = await files;
  const write = (path, text) => { py.FS.mkdirTree(path.slice(0, path.lastIndexOf("/"))); py.FS.writeFile(path, text); };
  for (const [path, text] of Object.entries(JSON.parse(plugin))) write("/plugin/" + path, text);
  write("/plugin/scripts/host.py", code);
  write("/plugin/scripts/shelf.py", shelfCode);
  py.runPython("import sys; sys.path.insert(0, '/plugin/scripts')");
  host = py.pyimport("host");
  note("Attention Diet loaded", from);
})()]);
engine.catch(error => note("Python failed: " + error.message));

// ---- the reader's files, private to them, in the page's database. What the documents mean is in shelf.py: here they are
// only read, written in the order it gives, and deleted when it says so. One job at a time, in `saving`.
const STALE = 3600000;
let shelf = null, inbox = null, saving = Promise.resolve(), unsaved = "", synced = 0, cleared = Date.now();
async function openShelf() {
  const [db, user] = await Promise.all([use("db"), use("user")]);
  const id = user && await user.id().catch(() => null);
  if (!db || !id) { unsaved = "This view cannot save. Open the page signed in to claude.ai to keep your feed."; note("no storage in this view"); return []; }
  shelf = db.doc("data/users/" + id + "/feed").collection("files");
  inbox = db.doc("data/users/" + id + "/feed").collection("inbox");
  journal = db.doc("data/users/" + id + "/feed").collection("log").doc(opened.replace(/[:.]/g, "-"));
  const from = performance.now(), rows = await allRows();
  note("read " + rows.length + " saved documents", from);
  return rows;
}
async function allRows() {  // the answer of the database itself: a copy kept in this browser may be old
  for (let turn = 0; turn < 8; turn++) {
    const found = await shelf.get();
    if (!found.metadata?.fromCache) { synced = Date.now(); return found.docs.map(doc => doc.data()); }
    await pause(1000);
  }
  throw new Error("Your saved feed cannot be reached right now. Reload the page to try again.");
}
async function inParallel(jobs) { const left = jobs.slice(); await Promise.all([0, 1, 2, 3].map(async () => { for (let job; (job = left.shift());) await job(); })); }
const clearUp = all => inParallel(JSON.parse(host.shelf_garbage(!!all)).map(id => () => shelf.doc(id).delete()));
async function store(docs) {
  if (!docs.length) return;
  const from = performance.now(), began = Date.now(), [id, save] = docs.pop();
  await inParallel(docs.map(([id, row]) => () => shelf.doc(id).set(row)));
  if (Date.now() - began > STALE) { synced = 0; throw new Error("this device was asleep"); }  // what it builds on may be gone
  await shelf.doc(id).set(save);
  host.shelf_written(save.id);
  note("saved", from);
}
// Take in what other devices saved. True if there was anything.
async function sync() {
  const got = JSON.parse(host.shelf_sync(JSON.stringify(await allRows())));
  if (got.started_over) { location.reload(); await new Promise(() => {}); }
  if (got.new) note("took over what another device saved");
  if (got.rules_lost) tell("Your rules were changed on another device at the same time. That change stayed; the one made here did not.");
  return got.new;
}
async function commit() {
  if (Date.now() - synced > STALE) await sync();
  try { await store(JSON.parse(host.shelf_save())); }
  catch (error) {
    if (!is(error, "quota_exceeded")) throw error;
    await clearUp();
    await store(JSON.parse(host.shelf_save()));
  }
  if (Date.now() - cleared > 24 * STALE) { cleared = Date.now(); await sync(); await clearUp().catch(() => {}); }  // a page left open for days
}
const is = (error, code) => error.code === code || String(error.message).includes(code);
let retry = null, failures = 0;
const LATE = "Your last change is not saved yet. Keep this page open, it tries again.";
function save() {
  if (!shelf || !host) return saving;
  clearTimeout(retry);
  return saving = saving.then(commit).then(() => { if ($("alarm").textContent === LATE) tell(""); failures = 0; return true; }, error => {
    note("saving failed: " + (error.code || error.message));
    if (is(error, "quota_exceeded")) { tell("The page's storage is full. Your last change shows here but is not saved."); return false; }
    if (is(error, "invalid_argument")) { tell("Your last change cannot be saved. It shows here until you close the page."); return false; }
    tell(LATE);
    retry = setTimeout(save, Math.min(60000, 3000 * 2 ** failures++));
    return false;
  });
}
function tell(text) { $("alert").hidden = !text; $("alarm").textContent = text; }
$("dismiss").onclick = () => tell("");
function catchUp(redraw, saves) {
  return saving = saving.then(async () => {
    if (saves && host.shelf_knows(saves)) return true;  // the page's own save, confirmed meanwhile
    if (!await sync()) return true;
    if (redraw && !checking) { await showFeed(); $("ask").hidden = !$("panel").hidden; }  // else the feed asks by itself, every minute and after a check
    return true;
  }).catch(error => { note("catching up failed: " + (error.code || error.message)); return false; });
}
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && watching) catchUp(true); });

// ---- what a computer added: packages of stories from the streams this page cannot read. They only add.
const refused = new Set(), stored = {};  // stored: package -> whether its stories are saved, still to come while they are
let taking = Promise.resolve();
function takeIn(docs) {
  const packages = {};
  for (const doc of docs) { const row = doc.data(); if (!refused.has(row.package)) (packages[row.package] ||= []).push({ ...row, doc: doc.id }); }
  return taking = taking.then(async () => {
    if (watching && !await catchUp()) { setTimeout(() => takeIn(docs), 30000); return; }  // a package may be for a feed that another device began
    for (const [name, rows] of Object.entries(packages).sort(([a], [b]) => a < b ? -1 : 1)) {
      if (rows.length < rows[0].count) continue;  // still arriving
      const clear = () => stored[name].then(ok => ok && Promise.all(rows.map(row => inbox.doc(row.doc).delete()))).catch(error => note("a package stays in the inbox: " + (error.code || error.message)));
      if (stored[name]) { clear(); continue; }
      const from = performance.now();
      try {
        const text = rows.sort((a, b) => a.i - b.i).map(row => row.text).join("");
        const got = await run("take_in", { package: JSON.parse(text) });
        note(got.already ? "package was taken in before" : "took in your computer's check: " + got.read + " read, " + got.kept + " kept", from);
        stored[name] = Promise.resolve(save());  // the stories show at once; the package goes when they are saved
        clear();
      } catch (error) {  // from another feed, or unreadable: its stories were never counted as read, so the next check reads them again
        refused.add(name);
        note("package refused: " + error.message);
        await Promise.all(rows.map(row => inbox.doc(row.doc).delete())).catch(() => {});
      }
    }
  });
}
let watching = false;
function watchInbox() {  // the feed page asks for new stories every minute, and shows them as "3 new"
  if (watching || !inbox?.onSnapshot) return;
  watching = true;
  shelf.where("kind", "==", "save").onSnapshot(found => { const saves = JSON.stringify(found.docs.map(doc => doc.data().id)); if (!host.shelf_knows(saves)) catchUp(false, saves); }, error => note("other devices cannot be watched: " + (error.code || error.message)));
  inbox.onSnapshot(found => { if (found.docs.length) takeIn(found.docs); }, error => note("the inbox cannot be watched: " + (error.code || error.message)));
}

// ---- Claude, as the reader's own
const sample = use("sample");
const pause = ms => new Promise(done => setTimeout(done, ms));
let calls = 0;
async function ask(prompt, options, what) {
  const claude = await sample;
  if (!claude) throw new Error("Claude cannot be asked in this view. Open the page signed in to claude.ai.");
  for (let turn = 0; ; turn++) {
    const from = performance.now();
    calls++;
    try {
      const reply = await claude.json(prompt, options);
      note(what, from);
      return reply;
    } catch (error) {
      note(what + " failed: " + (error.code || error.message), from);
      if (turn || !["rate_limited", "invalid_json", "upstream_error"].includes(error.code)) throw error;
      await pause(error.code === "rate_limited" ? 8000 : 500);
    }
  }
}
async function each(rows, work) {  // two at a time: more is refused
  const left = rows.slice();
  await Promise.all([0, 1].map(async () => { for (let row; (row = left.shift());) await work(row); }));
}

// One step of the plugin, run again with Claude's answers until it needs nothing more.
const localDay = () => { const d = new Date(); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, "0")).join("-"); };
async function run(name, args = {}, progress = () => {}) {
  await engine;
  const at = Date.now() / 1000, step = (n, a) => JSON.parse(host.step(n, JSON.stringify(a), at, localDay()));
  for (let round = 0; round < 8; round++) {
    const got = step(name, args);
    if (got.error) { note(name + " refused: " + got.error); throw new Error(got.error); }
    if (!got.need) return got.done;
    const { search, judge } = got.need;
    let done = 0;
    if (search.length) progress("Searching the web, 0 of " + search.length + " done");
    await each(search, async job => {
      try {
        const rows = await ask(job.prompt, { webSearch: true, modelTier: "default" }, "search " + job.list);
        const taken = step("found", { key: job.list, rows, most: job.most }).done;
        note("  " + taken.items + " usable stories" + (Object.keys(taken.dropped).length ? ", dropped " + JSON.stringify(taken.dropped) : ""));
      } catch (error) {
        step("found", { key: job.list, unavailable: "The search failed (" + (error.code || error.message) + ")" });
      }
      progress("Searching the web, " + (++done) + " of " + search.length + " done");
    });
    const total = judge.reduce((sum, job) => sum + job.items, 0);
    let read = 0;
    if (judge.length) progress("Reading " + total + (total === 1 ? " story" : " stories"));
    await each(judge, async job => {
      let rows = null;
      try { rows = await ask(job.prompt, { modelTier: "quick", cache: false }, "judge " + job.items + " items"); } catch (error) { /* held as unanswered, and asked again at the next check */ }
      step("answered", { jobs: job.jobs, rows });
      read += job.items;
      progress("Reading stories, " + read + " of " + total);
    });
  }
  throw new Error("The step did not finish");
}

// ---- the feed: the plugin's own page, whose server is the Python beside it
let owned = [], tracking = false, checking = null, frame = [];
for (const target of [window, document]) {
  const add = target.addEventListener.bind(target);
  target.addEventListener = (type, call, options) => { if (tracking) owned.push(() => target.removeEventListener(type, call, options)); add(type, call, options); };
}
const every = window.setInterval.bind(window);
window.setInterval = (...args) => { const id = every(...args); if (tracking) owned.push(() => clearInterval(id)); return id; };
window.fetch = async (path, options) => {
  if (String(path?.url || path).startsWith(PYODIDE)) return ownPython(path);
  if (typeof path !== "string" || path[0] !== "/") return realFetch(path, options);
  const reply = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  try {
    if (path === "/refresh" && options?.method === "POST") { const started = !checking; check().catch(() => {}); return reply({ started, running: true }, started ? 202 : 409); }
    const body = await run("route", { method: options?.method || "GET", path, body: options?.body ? JSON.parse(options.body) : null });
    if (options?.method === "POST") { save(); if (path === "/labels") rated(); }
    return reply(body);
  } catch (error) { return reply({ error: error.message }, 400); }
};
function check(search = true, progress = () => {}) {
  if (checking) return checking;
  const from = performance.now(), before = calls;
  const say = text => { host.running(true, text); progress(text); };
  checking = (async () => {
    await engine;
    host.fresh();
    say("Checking sources");
    try {
      const done = await run("check", { search }, say);
      const read = Object.values(done.lists).reduce((sum, list) => sum + list.looked_at, 0);
      host.running(false, null, JSON.stringify({ kept: done.kept, notices: done.notices }));
      note("check: " + read + " read, " + done.kept + " kept, " + done.folded + " repeats, " + (calls - before) + " Claude calls", from);
      save();
      return done;
    } catch (error) {
      host.running(false, null, JSON.stringify({ error: error.message }));
      throw error;
    } finally { checking = null; }
  })();
  return checking;
}
async function showFeed() {
  const from = performance.now(), html = await run("page");
  const doc = new DOMParser().parseFromString(html, "text/html"), page = document.getElementById("page");
  owned.forEach(undo => undo());
  owned = [];
  frame.forEach(node => node.remove());
  frame = [];
  page.textContent = "";
  document.getElementById("base").disabled = true;
  for (const style of doc.head.querySelectorAll("style")) { const copy = document.importNode(style, true); frame.push(copy); document.head.append(copy); }
  for (const { name, value } of [...doc.body.attributes]) document.body.setAttribute(name, value);
  const scripts = [...doc.querySelectorAll("script")].filter(s => !s.type || s.type === "text/javascript" || s.type === "module");
  scripts.forEach(s => s.remove());
  page.append(...[...doc.body.childNodes].map(node => document.importNode(node, true)));
  tracking = true;
  for (const old of scripts) { const script = document.createElement("script"); script.textContent = old.textContent; page.append(script); }
  tracking = false;
  $("setup").hidden = true;
  $("ask").hidden = false;
  note("feed drawn, " + page.querySelectorAll(".post").length + " stories", from);
}

// ---- setting up
let turns = [], draft = null;
const message = error => error.code === "not_granted" ? "Claude needs your permission to work in this page. Press the button again and allow it." : error.message;
function drawDraft() {
  const box = $("draft");
  box.hidden = !draft;
  box.textContent = "";
  $("start").hidden = !draft;
  $("send").textContent = draft ? "Change the draft" : "Draft my feed";
  $("send").className = draft ? "" : "go";
  $("wish").rows = draft ? 2 : 4;
  if (!draft) return;
  $("head").textContent = draft.name || "Your feed";
  $("wish").placeholder = "Something missing or wrong? Tell Claude.";
  box.style.cssText = "display:grid;gap:22px";
  const group = (title, rows, field, empty, more) => {
    const part = el("div", null, "field");
    part.append(el("h2", title));
    rows.forEach((row, i) => {
      const line = el("div", null, "line"), hold = el("div", null, "search"), drop = el("button", "✕");
      drop.type = "button";
      drop.setAttribute("aria-label", "Remove");
      drop.onclick = () => { rows.splice(i, 1); drawDraft(); };
      for (const name of field) {
        const key = name === "intent" && row.url ? "url" : name, input = el(key === "label" ? "input" : "textarea");
        if (key !== "label") input.rows = 2;
        input.value = key === "url" ? [].concat(row.url).join("\n") : key ? row[key] || "" : row;
        input.setAttribute("aria-label", title);
        input.oninput = () => { if (key === "url") row.url = input.value.split(/\s+/).filter(Boolean); else if (key) row[key] = input.value; else rows[i] = input.value; };
        hold.append(input);
      }
      line.append(hold, drop);
      part.append(line);
    });
    const add = el("button", more, "plain");
    add.type = "button";
    add.style.justifySelf = "start";
    add.onclick = () => { rows.push(empty()); drawDraft(); };
    part.append(add);
    box.append(part);
  };
  draft.exclude ||= [];
  group("Keep stories about", draft.interests, ["focus"], () => ({ focus: "" }), "Add a subject");
  group("Leave out", draft.exclude, [""], () => "", "Add something to leave out");
  group("Where Claude looks", draft.streams, ["label", "intent"], () => ({ label: "", intent: "", window_days: 7, max: 12 }), "Add a search");
}
function busy(form, text) {
  form.querySelectorAll("button,textarea,input").forEach(node => { node.disabled = !!text; });
}
$("tell").onsubmit = async event => {
  event.preventDefault();
  const text = $("wish").value.trim();
  if (!text) { $("wish").focus(); return; }
  const say = $("say");
  turns.push({ who: "reader", text: draft ? "The draft as I edited it: " + JSON.stringify(draft) + "\n" + text : text });
  busy($("tell"), true);
  say.className = "busy muted";
  say.textContent = host ? "Claude is reading what you wrote" : "Opening, then Claude reads what you wrote";
  try {
    const reply = await ask(await run("talk", { turns }), { modelTier: "default", cache: false }, "setup reply");
    turns.push({ who: "claude", text: reply.say || "" });
    if (reply.draft) { await run("documents", { draft: reply.draft }); draft = reply.draft; }
    $("wish").value = "";
    say.textContent = reply.say || "Here is a draft.";
    drawDraft();
  } catch (error) { turns.pop(); say.textContent = message(error); }
  say.className = "";
  busy($("tell"), false);
};
$("start").onclick = async () => {
  const say = $("say");
  busy($("tell"), true);
  busy($("draft"), true);
  say.className = "busy muted";
  scrollTo(0, 0);
  try {
    if (!await run("ready")) await run("create", { draft });
    await save();
    await check(true, text => { say.textContent = text; });
    turns = [];
    await showFeed();
    watchInbox();
  } catch (error) { say.textContent = message(error); }
  say.className = "";
  busy($("tell"), false);
  busy($("draft"), false);
};

// ---- the conversation beside the feed
function openPanel(text) {
  $("panel").hidden = false;
  $("ask").hidden = true;
  if (!$("thread").childElementCount) $("thread").append(el("p", "Say what to change. You see what it would do before anything changes.", "muted"));
  if (text) $("message").value = text;
  ideas();
  if (matchMedia("(min-width:700px)").matches || text) $("message").focus();
}
function closePanel() { $("panel").hidden = true; $("ask").hidden = false; }
window.attentionAsk = text => openPanel(/^Explore/.test(text) ? "Add a stream about " : /^Make/.test(text) ? "Make a new look: " : "Change the stream “" + (/“([^”]+)”/.exec(text)?.[1] || /stream ([^ :]+)/.exec(text)?.[1] || "") + "”: ");
$("ask").onclick = () => openPanel();
$("close").onclick = closePanel;
root.addEventListener("keydown", e => { if (e.key === "Escape" && !$("panel").hidden) closePanel(); });
async function ideas() {
  const box = $("ideas"), facts = await run("facts");
  box.textContent = "";
  const near = facts.helper, since = near ? facts.ratings - near.ratings : 0;
  $("helper").textContent = near ? "Your computer last checked " + new Date(near.at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) +
    (since > 0 ? ". It has not seen your " + (since === 1 ? "newest rating" : since + " newest ratings") + " yet." : near.ratings ? " and has all your ratings." : ".") :
    facts.sites ? "Your computer reads the sites you follow. In Claude Code, say “check my page”." : "";
  const add = (label, text, send) => { const b = el("button", label); b.type = "button"; b.onclick = () => { $("message").value = text; if (send) $("chat").requestSubmit(); else $("message").focus(); }; box.append(b); };
  if (facts.ratings) add("Tune from " + facts.ratings + (facts.ratings === 1 ? " rating" : " ratings"), "Look at my ratings and suggest the one change that would help most.", true);
  if (turns.length) return;
  add("New subject", "Add a subject: ");
  add("Follow a site", "Follow this site: ");
  add("New look", "Make it look like ");
}
async function rated() {
  const facts = await run("facts");
  if (facts.ratings && facts.ratings % 5 === 0) $("ask").textContent = "Tune from your ratings";
}
function put(...nodes) { $("thread").append(...nodes); nodes[nodes.length - 1].scrollIntoView({ block: "end" }); return nodes[0]; }
function stories(title, rows) {
  const part = el("div");
  part.append(el("strong", rows.length + " " + title));
  const list = el("ul", null, "small");
  rows.slice(0, 6).forEach(row => list.append(el("li", row.title)));
  if (rows.length > 6) list.append(el("li", "and " + (rows.length - 6) + " more", "muted"));
  if (rows.length) part.append(list);
  return part;
}
function where(path) {
  const [, area, id, kind] = path.split("/");
  return area === "coverage_threads" ? (id === "feeds" ? "Site your computer reads" : "Search") : kind === "interests" ? "Subject" : kind === "exclude" ? "Leave out" : "Rule";
}
async function propose(change, effect) {
  const card = el("div", null, "card");
  if (effect.kind === "rules") {
    for (const c of effect.changes) {
      const part = el("div");
      part.append(el("div", where(c.path), "muted small"));
      if (c.before) part.append(el("div", c.before, "was"));
      if (c.after) part.append(el("div", c.after));
      card.append(part);
    }
    if (effect.looked_at && !effect.would_leave.length && !effect.would_appear.length) card.append(el("p", "None of the stories you have would change. It counts for the next check.", "muted small"));
    else if (effect.looked_at) card.append(stories("would leave your feed", effect.would_leave), stories("would come in", effect.would_appear));
    if (effect.new_feeds.length) card.append(el("p", "Your computer reads this site at its next check. Its stories appear here after that.", "muted small"));
    if (effect.new_streams.length) card.append(el("p", "The new search runs when you agree.", "muted small"));
  } else {
    const t = change.theme, strip = el("div", null, "row");
    for (const mode of ["light", "dark"]) {
      const chip = el("div", t.name + ", " + mode);
      chip.style.cssText = `padding:14px 18px;border-radius:12px;background:${t[mode].background};color:${t[mode].text};border:1px solid ${t[mode].line};box-shadow:inset 4px 0 ${t[mode].accent}`;
      strip.append(chip);
    }
    card.append(strip);
  }
  const row = el("div", null, "row"), yes = el("button", effect.kind === "look" ? "Use this look" : "Change it", "go"), no = el("button", "Not now");
  row.append(yes, no);
  card.append(row);
  const settle = async (work, doing) => {
    const status = el("p", doing, "busy muted");
    row.replaceChildren(status);
    try { await work(text => { status.textContent = text; }); } catch (error) { row.replaceChildren(el("p", message(error))); }
  };
  no.onclick = () => { row.replaceChildren(el("p", "Nothing changed.", "muted")); turns.push({ who: "page", text: "The reader declined this change." }); };
  yes.onclick = () => settle(async say => {
    const made = await run("make_change", { change, base: effect.base });
    if (effect.kind === "rules") await check(effect.new_streams.length ? effect.new_streams : false, say);
    await save();
    await showFeed();
    $("ask").hidden = !$("panel").hidden;
    turns.push({ who: "page", text: "The reader agreed and the change is made." });
    const back = el("button", "Undo");
    back.onclick = () => settle(async say => {
      await run("undo", { what: made.undo });
      if (effect.kind === "rules") await check(false, say);
      await save();
      await showFeed();
      $("ask").hidden = !$("panel").hidden;
      turns.push({ who: "page", text: "The reader took this change back." });
      row.replaceChildren(el("p", "Undone.", "muted"));
    }, "Undoing");
    row.replaceChildren(el("p", "Changed."), back);
  }, "Changing");
  put(card);
}
$("chat").onsubmit = async event => {
  event.preventDefault();
  const text = $("message").value.trim();
  if (!text) return;
  turns.push({ who: "reader", text });
  put(el("p", text, "reader"));
  $("message").value = "";
  $("ask").textContent = "Ask Claude";
  busy($("chat"), true);
  const wait = put(el("p", "Thinking", "busy muted"));
  try {
    for (let turn = 0; ; turn++) {
      const reply = await ask(await run("talk", { turns: turns.slice(-16) }), { modelTier: "default", cache: false }, "chat reply");
      turns.push({ who: "claude", text: (reply.say || "") + (reply.change ? "\nProposed: " + JSON.stringify(reply.change).slice(0, 4000) : "") });
      if (!reply.change) { wait.remove(); put(el("p", reply.say)); break; }
      try {
        wait.textContent = "Trying it on the stories you have";
        const effect = await run("try_change", { change: reply.change }, say => { wait.textContent = "Trying it: " + say.toLowerCase(); });
        wait.remove();
        put(el("p", reply.say));
        await propose(reply.change, effect);
        break;
      } catch (error) {
        if (turn) throw error;
        turns.push({ who: "page", text: "The page refused this change: " + error.message + " Send a corrected one." });
      }
    }
  } catch (error) { wait.className = ""; wait.textContent = message(error); }
  busy($("chat"), false);
  ideas();
};
$("copylog").onclick = () => navigator.clipboard.writeText(log.join("\n")).then(() => { $("copylog").textContent = "Copied"; }, () => { $("copylog").textContent = "Select the text above"; });

const startOver = async event => {  // two presses: the first only says what the second does
  const button = event.currentTarget;
  if (!button.dataset.sure) { button.dataset.sure = "yes"; button.textContent = "Delete this feed and its ratings"; setTimeout(() => { delete button.dataset.sure; button.textContent = "Start over"; }, 6000); return; }
  button.disabled = true;
  clearTimeout(retry);
  saving = saving.then(async () => { try {  // the empty save goes first: from then on this feed is gone, whatever happens to the rest
    try { await sync(); } catch (error) { note("starting over: " + error.message); }
    await store(JSON.parse(host.shelf_save(true)));
    await clearUp(true);
    await inParallel((await inbox.get()).docs.map(doc => () => inbox.doc(doc.id).delete()));
    location.reload();
  } catch (error) { note("starting over failed: " + (error.code || error.message)); button.disabled = false; button.textContent = "That did not work. Try again"; } });
};
$("again").onclick = $("restart").onclick = startOver;

// ---- opening
async function open(state) {
  const opening = el("p", "Opening your feed", "busy muted");
  opening.style.cssText = "padding:40vh 20px 0;text-align:center";
  const slow = setTimeout(() => { opening.textContent = "Opening your feed. The first time takes a little longer."; }, 5000);
  try {
    const rows = await openShelf();
    let has = false;
    if (rows.length) { root.append(opening); await engine; has = host.shelf_open(JSON.stringify(rows)); }
    if (!has) {
      if (rows.length) clearUp(true).catch(() => {});  // what a "Start over" left
      $("setup").hidden = false;
      if (state?.draft) { draft = state.draft; turns = state.turns || []; drawDraft(); }
      if (state?.wish) $("wish").value = state.wish;
      if (unsaved) $("say").append(" " + unsaved);
    } else {
      if (inbox) await inbox.get().then(found => takeIn(found.docs), error => note("the inbox cannot be read: " + (error.code || error.message)));
      await showFeed();
      watchInbox();
      clearUp().catch(() => {});
    }
  } catch (error) {
    note("opening failed: " + error.message);
    $("setup").hidden = false;
    $("head").textContent = "This page could not open";
    $("say").textContent = error.message;
    $("tell").hidden = true;
    $("restart").hidden = !shelf || !host;
  } finally { clearTimeout(slow); opening.remove(); }
}
window.claude?.hot?.snapshot?.(() => ({ draft, turns, wish: $("wish").value }));
if (window.claude?.hot?.ready) window.claude.hot.ready(open); else open(window.claude?.hot?.data);
window.attentionLog = log;
}
