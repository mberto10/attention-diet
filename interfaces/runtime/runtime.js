/* What every interface shares: the feed's data, saving marks and states, new stories, refresh and errors.
   An interface calls Attention.interface(draw) and only decides where things go. */
var Attention = (function () {
  "use strict";
  var data = JSON.parse(document.getElementById("attention-data").textContent);
  var host = data.host || {}, items = data.feed || [], waiting = null, drawn = null, checking = false;
  var root = part("page"), statusLine = part("status"), tools = part("tools"), notices = part("notices");
  var listeners = [], fallback = false;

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
  function tell(text) { statusLine.textContent = text || ""; }
  function plural(n, word) { return n + " " + (n === 1 ? word : word.replace(/y$/, "ie") + "s"); }
  function ago(time) {
    var m = Math.max(0, Math.round((Date.now() - Date.parse(time)) / 60000));
    return isNaN(m) ? "" : m < 60 ? m + " min ago" : m < 1440 ? Math.round(m / 60) + " h ago" : plural(Math.round(m / 1440), "day") + " ago";
  }
  function safe(url) { return /^https:\/\//.test(url || "") ? url : null; }

  // ---- saving: a mark or a state is shown only once the server has it
  function post(path, body) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Attention-Token": host.token }, body: JSON.stringify(body) })
      .then(function (r) { if (!r.ok && r.status !== 409) throw new Error(String(r.status)); return r.json(); });
  }
  function changed(item) { listeners.forEach(function (listen) { listen(item); }); }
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
    item.seen = true;
    post("/seen", { key: item.key }).catch(function () { item.seen = false; });
  }

  // ---- ready-made pieces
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
      return el("p", { "data-part": "source" }, [item.needs_you ? "Needs you" : item.section, item.author, item.published && ago(item.published),
        item.stars && plural(item.stars, "star"), item.likes && plural(item.likes, "like"), item.comments && plural(item.comments, "comment")].filter(Boolean).join(" · "));
    },
    title: function (item) {
      var url = safe(item.url);
      return el("h2", { "data-part": "title" }, url ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, item.title) : item.title);
    },
    detail: function (item) {
      var text = item.text || "";
      return text && text.indexOf(item.title.replace(/…$/, "")) !== 0 ? el("p", { "data-part": "detail" }, text) : null;
    },
    media: function (item) {
      return safe(item.image) ? el("img", { "data-part": "media", src: item.image, alt: "", loading: "lazy", referrerpolicy: "no-referrer", onerror: function (e) { e.target.remove(); } }) : null;
    },
    why: function (item) { return item.reason ? el("p", { "data-part": "why" }, "Why it is here: " + item.reason) : null; },
    actions: actions
  };
  function story(item, pieces) {  // one story from the pieces you name, in that order
    var node = el("article", { "data-part": "story", "data-key": item.key, "data-service": item.service, "data-state": item.state, "data-label": item.label },
      (pieces || ["source", "title", "detail", "media", "actions"]).map(function (name) {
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
    fallback = true; keys.map = null; root.textContent = ""; root.removeAttribute("class");
    notices.append(el("p", { role: "alert", "data-part": "broken" }, "This interface has an error, so your stories are shown as a plain list. " + (error && error.message || error)));
    plain();
  }
  function draw() {
    root.textContent = ""; keys.map = null;
    if (!items.length) { root.append(el("p", { "data-part": "empty" }, "You’re all caught up.")); return; }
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
  function look() {
    return fetch("/feed").then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (latest) {
      host = latest.host;
      var known = {}, count = 0;
      items.forEach(function (item) { known[item.key] = item; });
      var next = latest.feed.map(function (item) {
        var old = known[item.key];
        if (old && !(old.state === "snoozed" && item.state === "new" && !old.saving)) return old;
        count += 1; return item;
      });
      if (count) { waiting = next; fresh.textContent = count + " new"; fresh.hidden = false; }
      return count;
    });
  }
  function refresh() {
    if (checking) return;
    checking = true; check.disabled = true; tell("Checking sources…");
    function over(text) { checking = false; check.disabled = false; tell(text); }
    function wait() {
      return fetch("/refresh").then(function (r) { return r.json(); }).then(function (now) {
        if (now.running) { tell((now.progress || "Checking sources") + "…"); return new Promise(function (go) { setTimeout(go, 1500); }).then(wait); }
        return look().then(function (count) { over(now.last && now.last.error ? "The check failed. Try again later." : count ? "" : "No new stories."); });
      });
    }
    post("/refresh", {}).then(wait).catch(function () { over("Couldn’t check. Is the feed still running?"); });
  }
  if (host.labels === "server") setInterval(function () { if (!document.hidden && !checking) look().catch(function () {}); }, 60000);

  (data.notices || []).concat(host.preview ? ["Preview with fictional stories. Your marks disappear when it stops."] : [])
    .forEach(function (text) { notices.append(el("p", {}, text)); });
  var passed = {}; (host.seen || []).forEach(function (key) { passed[key] = true; });
  items.forEach(function (item) { item.seen = !!passed[item.key]; });

  return { interface: function (run) { drawn = run; draw(); }, el: el, story: story, piece: PIECES, group: group, keys: keys, ago: ago,
    rate: rate, settle: settle, seen: seen, refresh: refresh, on: function (listen) { listeners.push(listen); } };
})();
