  // ---- contract: the run's lists as a map. Read only: a change is a request the reader hands an agent.
  byId("show-contract").hidden = !host.contract;
  var flow = byId("flow"), outline = null, drawnAt = 0, SVG = "http://www.w3.org/2000/svg";
  function shape(tag, attrs, text) {
    var node = document.createElementNS(SVG, tag);
    Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (text != null) node.textContent = text;
    flow.appendChild(node);
    return node;
  }
  function band(x0, a0, b0, x1, a1, b1, cls, ids) {  // from the span a0..b0 at x0 to the span a1..b1 at x1
    var m = (x0 + x1) / 2;
    shape("path", { "class": cls, d: "M" + x0 + " " + a0 + " C" + m + " " + a0 + " " + m + " " + a1 + " " + x1 + " " + a1 +
      " L" + x1 + " " + b1 + " C" + m + " " + b1 + " " + m + " " + b0 + " " + x0 + " " + b0 + " Z" }).dataset.ids = ids.join(" ");
  }
  function tag(x, y, anchor, name, n, cls, ids) {
    var text = shape("text", { x: x, y: y, "text-anchor": anchor, "dominant-baseline": "middle", "class": cls });
    text.appendChild(document.createTextNode(name + " "));
    var num = document.createElementNS(SVG, "tspan");
    num.setAttribute("class", "n");
    num.textContent = n.toLocaleString("en-GB");
    text.appendChild(num);
    text.dataset.ids = ids.join(" ");
    return text;
  }
  function wide(name, n) {  // how wide a label is, its count included
    var text = tag(0, 0, "start", name, n, "", []), width = text.getComputedTextLength();
    text.remove();
    return width;
  }
  function fit(name, n, room) {  // the name as long as it fits beside its count
    var cut = name;
    while (cut.length > 3 && wide(cut, n) > room) cut = cut.replace(/…$/, "").slice(0, -1).trim() + "…";
    return cut;
  }
  function hit(x, y, w, h, ids, label, open) {  // where a pointer traces a path; with `open`, a button too
    var area = shape("rect", { "class": "hit" + (open ? "" : " still"), x: x, y: y, width: Math.max(w, 0), height: h });
    area.dataset.ids = ids.join(" ");
    if (!open) return;
    area.setAttribute("tabindex", "0");
    area.setAttribute("role", "button");
    area.setAttribute("aria-label", label);
    area.addEventListener("click", open);
    area.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  }
  function drawFlow() {
    if (!outline || byId("contract-map").hidden || !flow.clientWidth) return;
    flow.textContent = "";
    var lists = outline.lists, W = flow.clientWidth, narrow = W < 520, bar = 7, gap = 12;
    var read = lists.reduce(function (s, l) { return s + l.judged; }, 0), k = 420 / Math.max(read, 1);
    var tall = function (n) { return Math.max(3, n * k); };
    var twice = {};
    lists.forEach(function (l) { twice[sourceName(l)] = (twice[sourceName(l)] || 0) + 1; });
    flow.classList.toggle("narrow", narrow);
    // Each side is as wide as its longest label, up to a part of the drawing; a longer name is cut.
    var room = narrow ? W * 0.3 : Math.min(230, W * 0.26), dropped = read - lists.reduce(function (s, l) { return s + l.kept; }, 0);
    var left = 0, right = dropped ? wide("Not shown", dropped) : 0;
    lists.forEach(function (l) {
      l.from_name = twice[sourceName(l)] > 1 ? readsTitle(l) : sourceName(l);
      l.from_label = fit(l.from_name, l.judged, room);
      l.to_label = fit(l.section || l.name.replace(/[-_]/g, " "), l.kept, room);
      left = Math.max(left, wide(l.from_label, l.judged));
      right = Math.max(right, wide(l.to_label, l.kept));
    });
    var xL = Math.ceil(left) + 9, xM = Math.round(W / 2 - bar / 2), xR = W - Math.ceil(right) - 9 - bar;
    var all = lists.map(function (l) { return l.list; });
    drawnAt = W;
    var y = 6;
    lists.forEach(function (l) { l.y = y; l.h = tall(l.judged); y += l.h + gap; });
    // The middle column: each classifier, and one gate for what the reader's sort rules decided without it.
    // A list's items split there; a path through the rules has an id of its own, so it can be traced alone.
    var bottom = y - gap, gates = [], by = {}, streams = {}, RULES = "#rules";
    function pass(l, id, name, read, kept, path) {
      if (!by[id]) gates.push(by[id] = { name: name, parts: [], read: 0, kept: 0 });
      by[id].parts.push({ l: l, read: read, kept: kept, path: path });
      by[id].read += read;
      by[id].kept += kept;
    }
    lists.forEach(function (l) {
      if (l.ruled) pass(l, RULES, "By your rules", l.ruled, l.ruled_kept, l.list + RULES);
      if (!l.judge) return;
      streams[l.judge] = (streams[l.judge] || 0) + 1;
      var known = outline.judges.filter(function (c) { return c.id === l.judge; })[0] || { name: l.judge };
      pass(l, l.judge, known.name, l.judged - l.ruled, l.kept - l.ruled_kept, l.list);
    });
    var used = gates.reduce(function (s, g) { return s + tall(g.read); }, 0);
    var between = gates.length > 1 ? Math.max(12, (bottom - 6 - used) / (gates.length - 1)) : 0;
    y = 6;
    gates.forEach(function (g) { g.y = y; g.h = tall(g.read); y += g.h + between; });
    var middle = y - between;
    y = 6;
    lists.forEach(function (l) { l.ky = y; l.kh = tall(l.kept); y += Math.max(l.kh, 6) + 14; });
    var sinkY = y + 14, sinkH = dropped * k, sinkAt = sinkY;
    var H = Math.max(bottom, middle, y, dropped ? sinkY + sinkH : 0) + 8;
    flow.setAttribute("height", H);
    flow.setAttribute("viewBox", "0 0 " + W + " " + H);
    function away(x, from, to, n, ids) {  // what was read and not shown falls to one band
      var part = dropped ? sinkH * n / dropped : 0;
      if (n > 0) band(x, from, to, xR, sinkAt, sinkAt + part, "rdrop", ids);
      sinkAt += part;
    }
    lists.forEach(function (l) {  // how tall one item is at each end, and how far each end is filled
      l.outEach = l.h / Math.max(l.judged, 1); l.inEach = l.kh / Math.max(l.kept, 1);
      l.outAt = l.y; l.inAt = l.ky;
    });
    function shownFrom(x, from, to, l, n, path) {
      if (n > 0) band(x, from, to, xR, l.inAt, l.inAt + l.inEach * n, "rkept", [path]);
      l.inAt += l.inEach * n;
    }
    gates.forEach(function (g) {
      var into = g.y, out = g.y, per = g.h / Math.max(g.read, 1), ids = g.parts.map(function (p) { return p.path; });
      g.parts.forEach(function (p) {
        if (p.read > 0) band(xL + bar, p.l.outAt, p.l.outAt + p.l.outEach * p.read, xM, into, into + per * p.read, "rin", [p.path]);
        p.l.outAt += p.l.outEach * p.read;
        into += per * p.read;
      });
      g.parts.forEach(function (p) { shownFrom(xM + bar, out, out + per * p.kept, p.l, p.kept, p.path); out += per * p.kept; });
      away(xM + bar, out, g.y + g.h, g.read - g.kept, ids);
      shape("rect", { "class": "node", x: xM, y: g.y, width: bar, height: g.h, rx: 2 });
      tag(narrow ? xM - 6 : xM + bar + 7, g.y + g.h / 2, narrow ? "end" : "start", g.name, g.read, "mid", ids);
      hit(xM - 12, g.y - 3, bar + 24, g.h + 6, ids);
    });
    lists.forEach(function (l) {
      var name = l.from_name, ids = [l.list, l.list + RULES];
      var judge = l.judge ? Object.assign({ count: streams[l.judge] }, outline.judges.filter(function (c) { return c.id === l.judge; })[0]) : null;
      var open = function () { openList(l, judge, outline); };
      if (!l.judge) {  // no classifier: every item no rule decided is kept, or a watch answers by itself
        var kept = l.kept - l.ruled_kept, rest = l.judged - l.ruled, until = l.outAt + l.outEach * kept;
        shownFrom(xL + bar, l.outAt, until, l, kept, l.list);
        away(xL + bar, until, l.outAt + l.outEach * rest, rest - kept, [l.list]);
      }
      shape("rect", { "class": "node", x: xL, y: l.y, width: bar, height: l.h, rx: 2 });
      tag(xL - 8, l.y + l.h / 2, "end", l.from_label, l.judged, "", ids);
      if (l.status && l.status !== "checked") shape("circle", { "class": "flag", cx: xL + bar / 2, cy: l.y - 5, r: 2.5 })
        .appendChild(document.createElementNS(SVG, "title")).textContent = "The last read of this stream " + (l.status === "failed" ? "failed" : "was not complete");
      shape("rect", { "class": "node kept", x: xR, y: l.ky, width: bar, height: l.kh, rx: 1.5 });
      tag(xR + bar + 8, l.ky + l.kh / 2, "start", l.to_label, l.kept, l.section ? "" : "quiet", ids);
      hit(0, l.y - gap / 2, xL + bar + 24, l.h + gap, ids, name + ": " + l.judged + " read, " +
        (l.ruled ? l.ruled + " decided by your rules, " : "") + l.kept + " kept. Open its rules.", open);
      hit(xR - 24, l.ky - 7, W - xR + 24, Math.max(l.kh, 6) + 14, ids);
      flow.lastChild.addEventListener("click", open);
      flow.lastChild.classList.remove("still");
    });
    if (dropped) {
      shape("rect", { "class": "node sink", x: xR, y: sinkY, width: bar, height: sinkH, rx: 2 });
      tag(xR + bar + 8, sinkY + sinkH / 2, "start", "Not shown", dropped, "quiet", all);
    }
    // Labels over every band, and what a pointer meets over the labels.
    flow.querySelectorAll("text").forEach(function (node) { flow.appendChild(node); });
    flow.querySelectorAll(".hit").forEach(function (node) { flow.appendChild(node); });
  }
  function trace(e) {
    var ids = e.target.classList && e.target.classList.contains("hit") ? e.target.dataset.ids.split(" ") : [];
    flow.classList.toggle("focus", ids.length > 0);
    flow.querySelectorAll("[data-ids]").forEach(function (node) {
      var mine = node.dataset.ids.split(" "), shared = new Set(mine.map(function (id) { return id.split("#")[0]; })).size > 1;
      var touches = ids.some(function (id) { return mine.indexOf(id) !== -1; });
      node.classList.toggle("on", touches && (!shared || node.classList.contains("rdrop") || node.classList.contains("mid")));
    });
  }
  flow.addEventListener("mouseover", trace);
  flow.addEventListener("focusin", trace);
  flow.addEventListener("mouseleave", function () { flow.classList.remove("focus"); });
  flow.addEventListener("focusout", function () { flow.classList.remove("focus"); });
  function listName(row) { return row.from && row.from.length ? "rest of " + row.from[0].replace(/[-_]/g, " ") : row.name.replace(/[-_]/g, " "); }
  function readsTitle(row) { return sourceName(row) + " · " + listName(row); }
  function count(n, one, many) { return n + " " + (n === 1 ? one : many || one + "s"); }
  function openList(row, judge, body) {
    var box = byId("contract-list"), back = el("button", "back");
    box.textContent = "";
    back.type = "button";
    back.innerHTML = svg('<path d="m14 7-5 5 5 5"/>');
    back.appendChild(document.createTextNode("All streams"));
    back.addEventListener("click", function () { box.hidden = true; byId("contract-map").hidden = false; drawFlow(); });
    var figure = el("p", "sub");
    add(figure, el("b", "", row.judged.toLocaleString("en-GB")), document.createTextNode(" read → "),
        el("b", "kept", row.kept.toLocaleString("en-GB")), document.createTextNode(" kept · " + body.days + " days"));
    add(box, back, add(el("div", "vtop"), el("h1", "", row.section || readsTitle(row)), figure),
        el("p", "lede", readsTitle(row) + (row.section ? "" : " · not shown in this feed")));
    function step(title) { var s = add(el("div", "cstep"), el("h2", "", title)); box.appendChild(s); return s; }
    function bullets(words, cls) { var ul = el("ul", cls); words.forEach(function (w) { ul.appendChild(el("li", "", w)); }); return ul; }
    add(step("Reads"), el("p", "", sourceName(row) + (row.agent ? ", read by your agent" : "") + (row.window ? ", " + row.window : "")),
        el("p", "mono", row.reads));
    if (row.rules.length) {
      var rules = step("Sorts by rule"), pair = el("div", "pair");
      [["keep", "Always keeps"], ["drop", "Always drops"]].forEach(function (kind) {
        var mine = row.rules.filter(function (r) { return r.then === kind[0]; });
        if (!mine.length) return;
        var chips = el("div", "chips" + (kind[0] === "drop" ? " drop" : ""));
        mine.forEach(function (r) { var chip = el("span", "", r.name); chip.title = r.says; chips.appendChild(chip); });
        pair.appendChild(add(el("div"), el("p", "quiet", kind[1] + " (" + count(mine.length, "rule") + ")"), chips));
      });
      add(rules, pair, el("p", "quiet", (row.ruled ? "They decided " + row.ruled.toLocaleString("en-GB") + " of " +
        row.judged.toLocaleString("en-GB") + " items in this time. " : "") + "No model is asked. The first rule that matches decides; hover a rule to see what it matches."));
    }
    if (judge) {
      var asked = step("Classified by " + judge.name), two = el("div", "pair");
      two.appendChild(add(el("div"), el("p", "quiet", "Looks for"), bullets(judge.interests)));
      if (judge.exclude.length) two.appendChild(add(el("div"), el("p", "quiet", "Not"), bullets(judge.exclude, "not")));
      if (judge.rubric && judge.rubric.levels && judge.rubric.levels.length) {
        asked.appendChild(el("p", "quiet", "Evidence rubric: " + judge.rubric.instruction +
          " (" + judge.rubric.levels.map(function (lvl, idx) { return idx + ": " + lvl; }).join(" · ") + ")"));
      }
      add(asked, two, el("p", "quiet", (judge.model ? "Model " + judge.model + ". " : "") +
        (judge.count > 1 ? "Also classifies " + count(judge.count - 1, "other stream") + ": a change to its wording changes them too." : "")));
    }
    var keeps = step("Keeps");
    keeps.appendChild(el("p", "", row.keep.charAt(0).toUpperCase() + row.keep.slice(1) + "."));
    if (row.threshold != null && row.threshold > 0 && row.threshold <= 1) {
      var scale = el("div", "cscale"), fill = el("i"), mark = el("b"), at = row.threshold * 100 + "%";
      fill.style.left = mark.style.left = at;
      var zero = el("span", "", "0"), here = el("span", "", String(row.threshold)), one = el("span", "", "1");
      zero.style.left = "0"; here.style.left = "calc(" + at + " + 6px)"; one.style.right = "0";
      keeps.appendChild(add(scale, fill, mark, zero, here, one));
    }
    var ask = el("button", "btn primary", "Ask your agent to change this");
    ask.type = "button";
    ask.addEventListener("click", function () {
      handOff("Change my Attention Diet contract " + row.contract + ", stream " + row.list +
        (row.section ? " (“" + row.section + "” in the feed)" : "") + ": ",
        "Copied for your agent. Paste it into your agent chat and say what should change.");
    });
    box.appendChild(add(el("div", "btns"), ask));
    byId("contract-map").hidden = true;
    box.hidden = false;
    window.scrollTo({ top: 0 });
  }
  // How far back the view counts: days or a date. Changing one sets the other; the server keeps the choice.
  var spanDays = byId("contract-days"), spanSince = byId("contract-since");
  byId("contract-span").addEventListener("submit", function (e) { e.preventDefault(); });
  [spanDays, spanSince].forEach(function (input) {
    input.addEventListener("change", function () {
      if (!input.checkValidity()) return;
      var choice = input === spanDays ? { days: Number(input.value) } : { since: input.value };
      fetch("/prefs", { method: "POST", headers: { "Content-Type": "application/json", "X-Attention-Token": host.token },
                        body: JSON.stringify({ contract: choice }) })
        .then(function (r) { if (!r.ok) throw new Error(); contractView(); })
        .catch(function () { byId("contract-sub").textContent = "Couldn’t change the time shown. Try again."; });
    });
  });
  function contractView() {
    var sub = byId("contract-sub");
    byId("contract-list").hidden = true;
    byId("contract-map").hidden = false;
    fetch("/contract").then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (body) {
      outline = body;
      var read = body.lists.reduce(function (s, l) { return s + l.judged; }, 0), kept = body.lists.reduce(function (s, l) { return s + l.kept; }, 0);
      sub.textContent = "";
      byId("contract-read").textContent = read.toLocaleString("en-GB");
      byId("contract-kept").textContent = kept.toLocaleString("en-GB");
      spanDays.value = body.days;
      spanSince.value = body.since;
      spanSince.max = body.today;
      byId("contract-span").hidden = false;
      byId("contract-title").title = body.contracts.map(function (c) { return c.id + " · revision " + c.revision; }).join(", ") +
        (body.budget_usd != null ? " · up to $" + body.budget_usd.toFixed(2) + " per run" : "");
      byId("contract-hint").hidden = !body.lists.length;
      if (window.matchMedia("(hover: none)").matches) byId("contract-hint").textContent = "Tap a source or a section to open its rules.";
      drawFlow();
    }).catch(function () { sub.textContent = "Couldn’t load the contract. Open the view again to retry."; });
  }
  function redraw() { if (flow.clientWidth !== drawnAt) drawFlow(); }  // its own height changing is no reason
  if (window.ResizeObserver) new ResizeObserver(redraw).observe(flow);
  else window.addEventListener("resize", redraw);

