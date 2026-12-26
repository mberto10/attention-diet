/* What every interface shares: the feed's data, saving marks and states, new stories, refresh and errors.
   An interface calls Attention.interface(draw) and only decides where things go. */
var Attention = (function () {
  "use strict";
  var data = JSON.parse(document.getElementById("attention-data").textContent);
  var host = data.host || {}, items = data.feed || [], waiting = null, drawn = null, options = {}, checking = false;
  var root = part("page"), statusLine = part("status"), tools = part("tools"), notices = part("notices");
  var listeners = [], bound = [], fallback = false, hush;

  function part(name) { return document.querySelector('[data-part="' + name + '"]'); }
  function el(tag, attrs) {  // el("p", {class: "x"}, "text", node): text is always set as text
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) {
      if (key.slice(0, 2) === "on") node.addEventListener(key.slice(2), attrs[key]);
      else if (attrs[key] != null && attrs[key] !== false) node.setAttribute(key, attrs[key] === true ? "" : attrs[key]);
    });
    Array.prototype.slice.call(arguments, 2).flat().forEach(function (child) { if (child != null && child !== false) node.append(child); });
    return node;
  }
  function tell(text) {
    statusLine.textContent = text || ""; clearTimeout(hush);
    var bar = part("bar");
    if (text && bar.popover) { if (bar.matches(":popover-open")) bar.hidePopover(); bar.showPopover(); }  // above a dialog the interface has open
    if (text && document.body.dataset.bare === "") hush = setTimeout(function () { statusLine.textContent = ""; }, 4000);
  }
  var standing = {};
  function stand(name, text) {  // a notice that stays while it is true: standing in the page, or in the floating bar of a bare one
    if (standing[name]) { standing[name].remove(); delete standing[name]; }
    if (!text) return;
    notices.append(standing[name] = el("p", { role: "alert" }, text));
    if (document.body.dataset.bare === "" && part("bar").popover) { if (part("bar").matches(":popover-open")) part("bar").hidePopover(); part("bar").showPopover(); }
  }
  function judged() {
    stand("unjudged", host.unjudged && plural(host.unjudged.items, "story") + " not judged. " + host.unjudged.why);
  }
  function plural(n, word) { return n + " " + (n === 1 ? word : word.replace(/([^aeiou])y$/, "$1ie") + "s"); }
  function ago(time) {
    var m = Math.max(0, Math.round((Date.now() - Date.parse(time)) / 60000));
    return isNaN(m) ? "" : m < 60 ? m + " min ago" : m < 1440 ? Math.round(m / 60) + " h ago" :
      m < 7 * 1440 ? plural(Math.round(m / 1440), "day") + " ago" :
      new Date(time).toLocaleDateString([], { day: "numeric", month: "short", year: m < 300 * 1440 ? undefined : "numeric" });
  }
  function who(item) {  // the author as a reader names them: no mail address, and a long list of names cut to the first
    var name = String(item.author || "").replace(/\s*<[^<>]*>\s*$/, "").replace(/^"(.*)"$/, "$1"), names = name.split(/,\s+/);
    return names.length > 3 ? names[0] + " and others" : name;
  }
  function detail(item) {  // the text without what the title already said: a post's title is the start of its text
    var text = item.text || "", cut = /…$/.test(item.title), head = item.title.replace(/\s*…$/, "");
    if (!text || text.indexOf(head) !== 0) return text;
    if (cut) return text.length > head.length + 1 ? "…" + text.slice(/\s/.test(text[head.length]) ? head.length + 1 : head.lastIndexOf(" ") + 1) : "";
    return /[\p{L}\p{N}]/u.test(text.slice(head.length)) ? text : "";
  }
  function also(item) {  // the other reports of the same event, or null: a closed list the reader can open
    var list = item.alternatives || [], fresh = list.filter(function (o) { return o.fresh; }).length;
    if (!list.length) return null;
    return el("details", { "data-part": "others" }, el("summary", {}, list.length + " more on this" + (fresh && !item.fresh ? " · " + fresh + " new" : "")),
      el("ul", {}, list.map(function (o) {
        var url = safe(o.url);
        return el("li", {}, url ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, o.title) : o.title,
          el("small", {}, [" " + (o.section || o.author || ""), o.published && ago(o.published)].filter(Boolean).join(" · ")));
      })));
  }
  function safe(url) { return /^https:\/\//.test(url || "") ? url : null; }

  // ---- saving: a mark or a state is shown only once the server has it
  function post(path, body) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Attention-Token": host.token }, body: JSON.stringify(body) })
      .then(function (r) { if (!r.ok && r.status !== 409) throw new Error(String(r.status)); return r.json(); });
  }
  function changed(item) { listeners.concat(bound).forEach(function (listen) { listen(item); }); }
  function save(item, path, body, apply, said) {
    if (item.saving) return Promise.resolve(false);
    item.saving = true;
    return post(path, body).then(function () { item.saving = false; apply(); tell(said); changed(item); return true; },
      function () { item.saving = false; tell("Couldn’t save. Is the feed still running? Try again."); return false; });
  }
  function rate(item, label, comment) {  // "like", "dislike", or null to take the mark back
    var note = label ? (comment === undefined ? item.comment : comment) || null : null;
    return save(item, "/labels", { key: item.key, list: item.list, run: item.run, label: label || "clear", comment: note },
      function () { item.label = label || null; item.comment = note; },
      label === "like" ? "Saved: more like this." : label ? "Saved: less like this." : "Mark removed.");
  }
  function settle(item, state) {  // "done", "snoozed" until tomorrow at 8, "dismissed", or "new" to take it back
    var until = null;
    if (state === "snoozed") { until = new Date(); until.setDate(until.getDate() + 1); until.setHours(8, 0, 0, 0); until = until.toISOString(); }
    return save(item, "/state", { key: item.key, state: state, until: until }, function () { item.state = state; },
      { done: "Marked done.", snoozed: "Back tomorrow at 8.", dismissed: "Dismissed.", "new": "Back on your list." }[state]);
  }
  function seen(item) {  // the reader moved past it
    if (item.needs_you || item.seen || host.labels !== "server") return;
    item.seen = true; changed(item);
    post("/seen", { key: item.key }).catch(function () { item.seen = false; changed(item); });
  }

  // ---- your own controls: any element becomes a working one, and keeps showing what is saved
  var RATINGS = { like: 1, dislike: 1 }, STATES = { done: 1, snoozed: 1, dismissed: 1 };
  function bind(node, item, action) {  // "like", "dislike", "done", "snoozed", "dismissed", or "comment" for an input
    var rates = action === "comment" || RATINGS[action];
    if (!rates && !STATES[action]) throw new Error("There is no action called " + action);
    var can = rates ? !item.needs_you && item.labels !== false && host.labels === "server" : item.needs_you && host.states;
    function on() { return rates ? item.label === action : item.state === action; }
    function paint() {
      if (action === "comment") { node.hidden = !can || !item.label; if (node !== document.activeElement) node.value = item.comment || ""; return; }
      node.hidden = !can; node.setAttribute("aria-pressed", String(on()));
    }
    if (action === "comment") {
      node.maxLength = 500;
      if (!node.getAttribute("aria-label")) node.setAttribute("aria-label", "Why? (optional)");
      node.addEventListener("keydown", function (e) { if (e.key === "Enter") node.blur(); });
      node.addEventListener("change", function () { if (item.label) rate(item, item.label, node.value.trim()); });
    } else {
      node.dataset[rates ? "feedback" : "state"] = action;
      node.addEventListener("click", function () { if (rates) rate(item, on() ? null : action); else settle(item, on() ? "new" : action); });
    }
    bound.push(function (which) { if (which === item) paint(); });
    paint();
    return node;
  }

  // ---- ready-made pieces, for an interface that wants them
  function actions(item) {
    var box = el("div", { "data-part": "actions", role: "group", "aria-label": "This story" });
    function button(text, on, run, hook) {
      return el("button", Object.assign({ type: "button", "aria-pressed": String(on), onclick: run }, hook), text);
    }
    function fill() {
      var typed = box.querySelector("input"), focus = box.contains(document.activeElement) && document.activeElement.textContent;
      if (typed && typed === document.activeElement) return;
      box.textContent = "";
      if (item.needs_you && host.states) {
        [["Done", "done"], ["Tomorrow", "snoozed"], ["Dismiss", "dismissed"]].forEach(function (row) {
          box.append(button(row[0], item.state === row[1], function () { settle(item, item.state === row[1] ? "new" : row[1]); }, { "data-state": row[1] }));
        });
      } else if (!item.needs_you && item.labels !== false && host.labels === "server") {
        [["More like this", "like"], ["Less like this", "dislike"]].forEach(function (row) {
          box.append(button(row[0], item.label === row[1], function () { rate(item, item.label === row[1] ? null : row[1]); },
            { "data-feedback": row[1], "data-key": item.key, "data-run": item.run }));
        });
        if (item.label) box.append(el("input", { value: item.comment || "", maxlength: 500, placeholder: "Why? (optional)", "aria-label": "Why? (optional)",
          onkeydown: function (e) { if (e.key === "Enter") e.target.blur(); },
          onchange: function (e) { rate(item, item.label, e.target.value.trim()); } }));
      }
      box.hidden = !box.children.length;
      if (focus) Array.from(box.children).forEach(function (b) { if (b.textContent === focus) b.focus(); });
    }
    box.update = fill; fill();
    return box;
  }
  var PIECES = {
    source: function (item) {
      return el("p", { "data-part": "source" }, [item.fresh && "New", item.needs_you ? "Needs you" : item.section, who(item), item.published && ago(item.published),
        item.stars && plural(item.stars, "star"), item.likes && plural(item.likes, "like"), item.comments && plural(item.comments, "comment")].filter(Boolean).join(" · "));
    },
    title: function (item) {
      var url = safe(item.url);
      return el("h2", { "data-part": "title" }, url ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, item.title) : item.title);
    },
    detail: function (item) {
      var text = detail(item);
      return text ? el("p", { "data-part": "detail" }, text) : null;
    },
    media: function (item) {
      return safe(item.image) ? el("img", { "data-part": "media", src: item.image, alt: "", loading: "lazy", referrerpolicy: "no-referrer", onerror: function (e) { e.target.remove(); } }) : null;
    },
    also: also,
    why: function (item) { return item.reason ? el("p", { "data-part": "why" }, "Why it is here: " + item.reason) : null; },
    actions: actions
  };
  function story(item, pieces) {  // one story from the pieces you name, in that order
    var node = el("article", { "data-part": "story", "data-key": item.key, "data-service": item.service, "data-state": item.state, "data-label": item.label },
      (pieces || ["source", "title", "detail", "media", "also", "actions"]).map(function (name) {
        if (!PIECES[name]) throw new Error("There is no piece called " + name + ". Use: " + Object.keys(PIECES).join(", "));
        return PIECES[name](item);
      }));
    node.item = item;
    return node;
  }
  listeners.push(function (item) {
    document.querySelectorAll('[data-part="story"]').forEach(function (node) {
      if (node.item !== item) return;
      node.dataset.state = item.state; node.dataset.label = item.label || "";
      node.querySelectorAll('[data-part="actions"]').forEach(function (box) { box.update(); });
    });
  });
  function group(list, by) {  // [{name, items}] in the feed's order; by: a field's name or a function
    var out = [], at = {};
    list.forEach(function (item) {
      var name = String((typeof by === "function" ? by(item) : item[by]) || "Other");
      if (!Object.prototype.hasOwnProperty.call(at, name)) { at[name] = { name: name, items: [] }; out.push(at[name]); }
      at[name].items.push(item);
    });
    return out;
  }
  function keys(map) {  // {ArrowRight: run}: never while the reader types or presses a shortcut
    keys.map = map;
  }
  document.addEventListener("keydown", function (e) {
    var run = keys.map && keys.map[e.key];
    if (!run || e.metaKey || e.ctrlKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
    e.preventDefault(); run(e);
  });

  // ---- drawing: once, and again only when the reader asks for the new stories
  function plain() { items.forEach(function (item) { root.append(story(item)); }); root.style.cssText = "max-width:680px;margin:0 auto;padding:20px;display:grid;gap:32px"; }
  function broke(error) {  // the stories stay readable whatever the interface does
    if (fallback) return;
    fallback = true; keys.map = null; bound = []; delete document.body.dataset.bare; part("bar").removeAttribute("popover");
    document.querySelectorAll("script ~ style").forEach(function (own) { own.remove(); });  // the plain list keeps the plain look
    document.querySelector('[data-part="bar"]').after(notices); root.textContent = ""; root.removeAttribute("class");
    notices.append(el("p", { role: "alert", "data-part": "broken" }, "This interface has an error, so your stories are shown as a plain list. " + (error && error.message || error)));
    plain();
  }
  function light(colour) {  // relative luminance of any CSS colour
    var paper = document.createElement("canvas").getContext("2d", { willReadFrequently: true }); paper.fillStyle = colour; paper.fillRect(0, 0, 1, 1);
    var c = Array.from(paper.getImageData(0, 0, 1, 1).data).slice(0, 3).map(function (v) { v /= 255; return v <= .04045 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); });
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2];
  }
  // Without a bar the runtime's own words float over the layout: in its colours, whatever they are. A layout that paints
  // its own surfaces may leave a text colour on the body that cannot be read there: then black or white, whichever can.
  function blend() {
    if (!("bare" in document.body.dataset)) return;
    var ground = [document.body, document.documentElement].map(function (node) { return getComputedStyle(node).backgroundColor; })
      .filter(function (colour) { return !/^transparent$|, 0\)$/.test(colour); })[0];
    if (!ground) return;
    part("bar").style.setProperty("--ground", ground); var text = getComputedStyle(document.body).color, under = light(ground), over = light(text);
    if ((Math.max(under, over) + .05) / (Math.min(under, over) + .05) < 4.5) text = under > .18 ? "#101113" : "#F4F4F2";
    part("bar").style.setProperty("--text", text);
  }
  matchMedia("(prefers-color-scheme:dark)").addEventListener("change", function () { setTimeout(blend); });
  function draw() {
    arrange(); blend();
  }
  function arrange() {
    root.textContent = ""; keys.map = null; bound = [];
    if (!tools.isConnected) part("bar").append(tools);  // a layout may have placed them on the page it drew before
    if (!items.length && !(options.empty && !fallback)) { root.append(el("p", { "data-part": "empty" }, "You’re all caught up.")); return; }
    if (fallback) { plain(); return; }
    try {
      drawn({ title: document.title, requests: items.filter(function (i) { return i.needs_you; }), stories: items.filter(function (i) { return !i.needs_you; }) }, root);
    } catch (error) { broke(error); }
  }
  window.addEventListener("error", function (e) { if (e.error || e.message) broke(e.error || e.message); });
  document.addEventListener("DOMContentLoaded", function () {
    if (!drawn && !fallback) broke("It never called Attention.interface().");
  });

  // ---- new stories wait behind a button, so nothing moves under the reader
  var fresh = el("button", { type: "button", class: "main", "data-part": "new", hidden: true, onclick: function () {
    items = waiting; waiting = null; fresh.hidden = true; tell(""); draw(); window.scrollTo(0, 0);
  } });
  var check = el("button", { type: "button", "data-part": "refresh", hidden: !host.refresh, onclick: refresh }, "Refresh");
  tools.append(fresh, check);
  var missed = 0, CLOSED = "This feed has closed, so nothing new arrives and marks are not saved. Say “open my feed” in your agent chat to bring it back.";
  function check_in() {  // the server ends with the session that opened it, and the page must not look up to date then
    if (checking) return;
    look().catch(function () { missed += 1; if (missed > 1) stand("closed", host.preview ? "This preview has closed." : CLOSED); else setTimeout(check_in, 3000); });
  }
  function look() {
    return fetch("/feed").then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (latest) {
      host = latest.host; missed = 0; stand("closed", ""); judged();
      var known = {}, count = 0;
      items.forEach(function (item) { known[item.key] = item; });
      var next = latest.feed.map(function (item) {
        var old = known[item.key];
        if (old) old.alternatives = item.alternatives;  // another report of its event: listed when the story is opened, not a new story
        if (old && !(old.state === "snoozed" && item.state === "new" && !old.saving)) return old;
        count += 1; return item;
      });
      if (count) { waiting = next; fresh.textContent = count + " new"; fresh.hidden = false; }
      return count;
    });
  }
  function refresh(running) {
    if (checking) return;
    checking = true; check.disabled = true; tell("Checking sources…");
    function over(text) { checking = false; check.disabled = false; tell(text); }
    function wait() {
      return fetch("/refresh").then(function (r) { return r.json(); }).then(function (now) {
        if (now.running) { tell((now.progress || "Checking sources") + "…"); return new Promise(function (go) { setTimeout(go, 1500); }).then(wait); }
        return look().then(function (count) { over(now.last && now.last.error ? "The check failed. Try again later." : count || host.unjudged ? "" : "No new stories."); });
      });
    }
    (running === true ? wait() : post("/refresh", {}).then(wait)).catch(function () { over("Couldn’t check."); check_in(); });
  }
  if (host.labels === "server") {
    setInterval(function () { if (!document.hidden) check_in(); }, 60000);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) check_in(); });
  }

  // What is new next time starts from here, once the page was really on screen.
  function looked() {
    if (document.visibilityState !== "visible") return;
    document.removeEventListener("visibilitychange", looked);
    post("/look", {}).catch(function () {});
  }
  if (host.labels === "server" && !host.preview && !navigator.webdriver) { document.addEventListener("visibilitychange", looked); looked(); }  // an agent checking the page is not the reader looking
  if (host.refreshing) refresh(true);
  else if (host.schedule === "open") post("/opened", {}).then(function (result) { if (result.started) refresh(true); }).catch(function () {});

  (data.notices || []).concat(host.copy ? ["A copy of your feed to try things in. Nothing you press here reaches your real feed."] :
      host.preview ? ["Preview with fictional stories. Your marks disappear when it stops."] : [])
    .forEach(function (text) { notices.append(el("p", {}, text)); });
  judged();
  function bare() {
    document.body.dataset.bare = "";
    part("bar").prepend(notices); part("bar").popover = "manual";
    Array.from(notices.children).forEach(function (p) { p.append(el("button", { type: "button", onclick: function () { p.remove(); } }, "OK")); });
  }
  var passed = {}; (host.seen || []).forEach(function (key) { passed[key] = true; });
  items.forEach(function (item) { item.seen = !!passed[item.key]; });

  return { interface: function (run, wants) {  // bare: the whole window is yours; empty: draw is also called without stories
      drawn = run; options = wants || {}; if (options.bare) bare(); draw(); },
    tools: tools, bind: bind, el: el, story: story, picture: PIECES.media, group: group, keys: keys, ago: ago, who: who, detail: detail, also: also,
    rate: rate, settle: settle, seen: seen, refresh: refresh, on: function (listen) { bound.push(listen); } };
})();
