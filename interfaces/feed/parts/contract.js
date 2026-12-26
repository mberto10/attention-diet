  // ---- contract: the run's streams as a list, and one stream opened as the steps a reader can change.
  // The server decides what a change would have shown (editor.py), so the page holds no rule of its own.
  byId("show-contract").hidden = !host.contract;
  var drafts = {};  // a change not saved yet, per stream: kept while the page is open
  function listName(row) { return row.from && row.from.length ? "rest of " + row.from[0].replace(/[-_]/g, " ") : row.name.replace(/[-_]/g, " "); }
  function readsTitle(row) { return sourceName(row) + " · " + listName(row); }
  function count(n, one, many) { return n + " " + (n === 1 ? one : many || one + "s"); }
  function button(cls, text, click) {
    var b = el("button", cls, text);
    b.type = "button";
    b.addEventListener("click", click);
    return b;
  }
  function field(tag, label, value, change, on) {
    var node = el(tag);
    node.setAttribute("aria-label", label);
    if (tag === "input") node.type = "text";
    if (value != null) node.value = value;
    if (change) node.addEventListener(on || "input", function () { change(node.value); });
    return node;
  }
  function choice(label, options, value, change) {
    var node = field("select", label);
    options.forEach(function (o) { var option = el("option", "", o[1]); option.value = o[0]; node.appendChild(option); });
    node.value = value;
    node.addEventListener("change", function () { change(node.value); });
    return node;
  }
  function streams(body) {
    var box = byId("streams");
    box.textContent = "";
    body.lists.forEach(function (row) {
      var b = button("stream", "", function () { openStream(row); }), bar = el("span", "bar"), kept = el("i");
      var failed = row.status && row.status !== "checked";
      kept.style.width = (row.judged ? 100 * row.kept / row.judged : 0) + "%";
      add(b, add(el("span", "who"), el("b", "", row.section || listName(row)),
                 el("small", failed ? "bad" : "", sourceName(row) + (drafts[row.list] ? " · not saved" : failed ? " · last read " + (row.status === "failed" ? "failed" : "not complete") :
                   row.section ? "" : " · not in this feed"))),
          add(bar, kept), el("span", "n", row.kept.toLocaleString("en-GB") + " of " + row.judged.toLocaleString("en-GB")));
      b.dataset.list = row.list;
      b.setAttribute("aria-label", (row.section || readsTitle(row)) + ": " + row.kept + " shown of " + row.judged + " read. Open to change it.");
      box.appendChild(b);
    });
  }
  function send(path, body) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Attention-Token": host.token }, body: JSON.stringify(body) })
      .then(function (r) { return r.json().then(function (out) { if (!r.ok) throw new Error(out.error || "The feed did not answer"); return out; }); });
  }
  function askAgent(row) {
    return button("btn", "Ask your agent", function () {
      handOff("Change my Attention Diet contract " + row.contract + ", stream " + row.list + (row.section ? " (“" + row.section + "” in the feed)" : "") + ": ",
        "Copied for your agent. Paste it into your agent chat and say what should change.");
    });
  }
  // While a change is reviewed, a theme's own CSS steps aside: someone else's styling must not hide what the reader agrees to.
  function plainly(on) { byId("theme-css").media = on && document.body.dataset.view === "contract" && !byId("contract-list").hidden ? "not all" : ""; }
  function backToStreams() {
    byId("contract-list").hidden = true;
    byId("contract-map").hidden = false;
    contractView();
  }
  function head(row) {
    var back = button("back", "", backToStreams);
    back.innerHTML = svg('<path d="m14 7-5 5 5 5"/>');
    back.appendChild(document.createTextNode("All streams"));
    return back;
  }
  function openStream(row) {
    var box = byId("contract-list");
    box.textContent = "";
    add(box, head(row), el("p", "sub", "Loading…"));
    byId("contract-map").hidden = true;
    box.hidden = false;
    window.scrollTo({ top: 0 });
    if (!row.editable) {  // a watch: its questions are asked by the search itself
      box.lastChild.remove();
      add(box, el("h1", "", row.section || readsTitle(row)), el("p", "said", "It " + row.reads + " and shows " + row.keep + "."), add(el("div", "btns"), askAgent(row)));
      return;
    }
    send("/stream", { list: row.list }).then(function (body) { editStream(row, body); })
      .catch(function (error) { if (box.lastChild) box.lastChild.textContent = "Couldn’t open this stream: " + error.message; });
  }
  function fresh(body) {  // the form as installed
    var f = body.fields;
    return { base: body.base, name: f.name, reads: f.reads.text != null ? f.reads.text : (f.reads.values || []).slice(), remove: [], add: [],
             looks: (f.looks || []).map(function (i) { return { id: i.id, focus: i.focus }; }), leaves: (f.leaves || []).slice(), scope: "here",
             keep: f.keep && Object.assign({}, f.keep) };
  }
  function payload(row, body, d) {
    var f = body.fields, out = { list: row.list, base: d.base, rules: { remove: d.remove, add: d.add } };
    if (f.name != null) out.name = d.name;
    if (f.reads.kind) out.reads = d.reads;
    if (f.looks) { out.looks = d.looks; out.leaves = d.leaves; out.scope = d.scope; }
    if (f.keep) out.keep = d.keep;
    return out;
  }
  function editStream(row, body, saved) {
    var box = byId("contract-list"), f = body.fields, d = drafts[row.list] || fresh(body), asked = 0, timer = 0, reviewing = false, busy = false;
    box.textContent = "";
    var title = f.name != null ? field("input", "Name in your feed", d.name, function (v) { d.name = v; changed(); }) : el("h1", "", readsTitle(row));
    if (f.name != null) title.maxLength = 60;
    title.classList.add("title");
    add(box, head(row), title, el("p", "lede", readsTitle(row) + (row.section ? "" : " · not in this feed")));

    function step(name, when, icon) {
      var card = add(el("section", "ed"), add(el("div", "edh"), el("h2", "", name), el("span", "", when)));
      card.setAttribute("aria-label", name);
      box.appendChild(card);
      return card;
    }
    function chips(holder, rows) {
      holder.textContent = "";
      rows.forEach(function (r) {
        var chip = el("span", "chip" + (r.cls ? " " + r.cls : ""), r.text);
        if (r.title) chip.title = r.title;
        if (r.drop) {
          var x = button("", "", r.drop);
          x.setAttribute("aria-label", "Remove " + r.text);
          x.innerHTML = svg('<path d="M7 7l10 10M17 7 7 17"/>');
          chip.appendChild(x);
        }
        holder.appendChild(chip);
      });
    }
    function adder(holder, placeholder, take, before) {
      var input = field("input", placeholder);
      input.placeholder = placeholder;
      var form = el("form", "adder");
      form.addEventListener("submit", function (e) {
        e.preventDefault();
        var value = input.value.trim();
        if (!value) return input.focus();
        input.value = "";
        take(value);
        changed();
      });
      (before || []).forEach(function (node) { form.appendChild(node); });
      holder.appendChild(add(form, input, el("button", "btn", "Add")));
    }

    var reads = step("Reads", f.reads.kind ? "From the next check" : "");
    if (f.reads.values) {
      var values = el("div", "chipset"), what = { url: "a feed address", subreddits: "a subreddit", channels: "a channel, such as @name", accounts: "an account" }[f.reads.kind] || "a search";
      var drawReads = function () {
        chips(values, d.reads.map(function (v) {
          return { text: v, cls: f.reads.values.indexOf(v) === -1 ? "new" : "",
                   drop: d.reads.length > 1 ? function () { d.reads = d.reads.filter(function (x) { return x !== v; }); drawReads(); changed(); } : null };
        }));
      };
      reads.appendChild(values);
      drawReads();
      adder(reads, "Add " + what, function (v) { if (d.reads.indexOf(v) === -1) d.reads.push(v); drawReads(); });
    } else if (f.reads.text != null) {
      reads.appendChild(field("textarea", "What to search for", d.reads, function (v) { d.reads = v; changed(); }));
    } else reads.appendChild(el("p", "said", f.reads.says.charAt(0).toUpperCase() + f.reads.says.slice(1)));

    var rules = step("Your rules", "Before any scoring"), set = el("div", "chipset"), rule = { field: "subject", then: "drop" };
    var words = { subject: "title", text: "text", from: "sender", url: "link" };
    var drawRules = function () {
      chips(set, d.add.map(function (r) {
        return { text: (r.then === "keep" ? "Show " : "Hide ") + "“" + r.word + "” in the " + words[r.field], cls: "new",
                 drop: function () { d.add.splice(d.add.indexOf(r), 1); drawRules(); changed(); } };
      }).concat(f.rules.filter(function (r) { return d.remove.indexOf(r.name) === -1; }).map(function (r) {
        return { text: (r.then === "keep" ? "Show " : "Hide ") + r.label, title: r.says + (r.used ? ". Another stream reads what this rule sorts out." : ""),
                 drop: r.used ? null : function () { d.remove.push(r.name); drawRules(); changed(); } };
      })));
    };
    rules.appendChild(set);
    drawRules();
    adder(rules, "Word or phrase", function (v) { d.add.unshift({ field: rule.field, word: v, then: rule.then }); drawRules(); }, [
      choice("What the rule does", [["drop", "Always hide"], ["keep", "Always show"]], rule.then, function (v) { rule.then = v; }),
      choice("Where the word is", [["subject", "title has"], ["text", "text has"], ["from", "sender has"], ["url", "link has"]], rule.field, function (v) { rule.field = v; })]);

    var again = el("div", "again");
    if (f.looks) {
      var looks = step("Looks for", "Judged by a model");
      var lines = function (list, label, read, write) {
        var holder = el("div");
        var line = function (item) {
          var area = field("textarea", label, read(item), function (v) { list[list.indexOf(item)] = item = write(item, v); changed(); });
          area.rows = 1;
          area.maxLength = 2000;
          holder.appendChild(area);
          return area;
        };
        list.forEach(line);
        looks.appendChild(holder);
        looks.appendChild(button("btn more-line", "Add", function () { var item = write({}, ""); list.push(item); line(item).focus(); }));
      };
      lines(d.looks, "Looks for", function (i) { return i.focus; }, function (i, v) { return i.id ? { id: i.id, focus: v } : { focus: v }; });
      looks.appendChild(el("p", "quiet", "Leaves out"));
      // each line is an object while it is edited, so two equal lines stay two
      d.lines = d.lines || d.leaves.map(function (t) { return { text: t }; });
      lines(d.lines, "Leaves out", function (i) { return i.text; }, function (i, v) { i = { text: v }; return i; });
      if (f.shared.length) looks.appendChild(add(el("label", "scope", "New wording applies to "),
        choice("Where new wording applies", [["here", "only this stream"], ["all", "also " + f.shared.join(", ")]], d.scope, function (v) { d.scope = v; changed(); })));
      looks.appendChild(again);
    }

    var shows = step("Shows", "Previewed on recent items"), strip = null, drag = null, ends = null, told = null;
    if (f.keep) {
      var limits = el("div", "limits"), share = f.keep.share != null, most = field("input", share ? "Best share in percent" : "Most items per check", share ? d.keep.share : d.keep.most, function (v) {
        var n = v === "" ? null : Number(v);
        if (n !== null && (!Number.isInteger(n) || n < 1 || n > 100) || share && n === null) return;
        d.keep[share ? "share" : "most"] = n;
        changed();
      });
      most.type = "number"; most.min = 1; most.max = 100; most.placeholder = "all";
      add(limits, add(el("label", "", share ? "The best " : "Up to "), most, document.createTextNode(share ? " % per check" : " per check")));
      if (f.keep.by === "upvotes" || body.items.some(function (i) { return i.upvotes; }))
        limits.appendChild(add(el("label", "", "starting with "), choice("Order", [["relevance", "the best match"], ["upvotes", "the most upvoted"]], d.keep.by, function (v) { d.keep.by = v; changed(); })));
      shows.appendChild(limits);
      if (body.items.some(function (i) { return i.score != null; })) {
        strip = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        strip.setAttribute("class", "strip");
        strip.setAttribute("role", "img");
        drag = field("input", "Lowest match shown", null, function (v) { d.keep.least = Number(v); mark(); changed(60); });
        drag.type = "range"; drag.min = 0; drag.max = 1; drag.step = 0.01; drag.value = d.keep.least;
        ends = add(el("div", "ends"), el("span", "", "Weak match"), el("b"), el("span", "", "Strong match"));
        told = el("p", "told quiet", "Hover a dot to see the item");
        add(shows, strip, drag, ends, told, add(el("p", "key quiet"), add(el("span"), el("i", "shown"), document.createTextNode("shown")),
          add(el("span"), el("i", "over"), document.createTextNode("over the limit")), add(el("span"), el("i", "out"), document.createTextNode("left out by your wording")), add(el("span"), el("i"), document.createTextNode("too weak"))));
      }
    } else shows.appendChild(el("p", "said", "Every new item, unless a rule hides it."));
    var result = el("div", "result");
    shows.appendChild(result);

    var foot = el("div", "edfoot"), review = el("ul"), say = el("p", "quiet"), acts = el("div", "btns");
    say.setAttribute("role", "status");
    var discard = button("btn", "Discard", function () { delete drafts[row.list]; openStream(row); });
    var go = button("btn primary", "Review", function () {
      if (!reviewing) { reviewing = true; return draw(body); }
      busy = true; draw(body);
      send("/stream/save", payload(row, body, d)).then(function (out) {
        delete drafts[row.list];
        if (out.fields.name != null) row.section = out.fields.name;
        editStream(row, out, out.undo);
      }).catch(function (error) { busy = false; draw(body); say.textContent = "Couldn’t save: " + error.message; });
    });
    var undo = button("btn", "Undo", function () {
      undo.disabled = true;
      send("/stream/undo", saved).then(function (out) {
        if (out.fields.name != null) row.section = out.fields.name;
        editStream(row, out);
        tell("Change undone");
      }).catch(function (error) { undo.disabled = false; say.textContent = "Couldn’t undo: " + error.message; });
    });
    add(box, add(foot, review, add(el("div", "bar"), say, add(acts, askAgent(row), undo, discard, go))));

    function mark() {  // the bar follows the pointer; the items follow the server
      if (!strip) return;
      var line = strip.querySelector("line"), x = 9 + d.keep.least * (strip.clientWidth - 18);
      ends.children[1].textContent = "from " + d.keep.least.toFixed(2);
      if (line) { line.setAttribute("x1", x); line.setAttribute("x2", x); }
    }
    function drawStrip(items) {
      var W = strip.clientWidth, NS = "http://www.w3.org/2000/svg", columns = {}, slots = Math.max(20, Math.floor((W - 18) / 9)), tallest = 1;
      if (!W) return;
      var dots = items.filter(function (i) { return i.score != null; }).map(function (i) {
        var at = Math.round(i.score * slots);
        columns[at] = (columns[at] || 0) + 1;
        tallest = Math.max(tallest, columns[at]);
        return { item: i, x: 9 + at / slots * (W - 18), n: columns[at] };
      });
      var gap = Math.min(9, 160 / tallest), H = Math.max(44, tallest * gap + 10);
      strip.textContent = "";
      strip.setAttribute("height", H);
      strip.setAttribute("viewBox", "0 0 " + W + " " + H);
      strip.setAttribute("aria-label", dots.length + " recent items by how well they match, " + dots.filter(function (p) { return p.item.state === "shown"; }).length + " shown");
      var line = document.createElementNS(NS, "line");
      line.setAttribute("y1", 0); line.setAttribute("y2", H);
      strip.appendChild(line);
      dots.forEach(function (p) {
        var dot = document.createElementNS(NS, "circle");
        dot.setAttribute("cx", p.x); dot.setAttribute("cy", H - 5 - (p.n - 1) * gap); dot.setAttribute("r", Math.min(3.8, gap / 2 + 0.3));
        dot.setAttribute("class", p.item.state);
        dot.addEventListener("mouseenter", function () {
          told.textContent = p.item.score.toFixed(2) + (p.item.upvotes ? " · " + num(p.item.upvotes) + " upvotes" : "") + " · " + p.item.title;
          told.title = p.item.reason;
        });
        strip.appendChild(dot);
      });
      mark();
    }
    function draw(now) {
      body = Object.assign({}, now, { fields: f });
      if (strip) drawStrip(now.items);
      result.textContent = "";
      if (!now.checks) result.appendChild(el("p", "quiet", "No recent items to preview yet."));
      else {
        var p = el("p", "", "In the last " + count(now.checks, "check") + ": ");
        add(p, el("b", "", count(now.shown, "item")), document.createTextNode(" shown" + (now.shown !== now.was ? ", was " + now.was : "")));
        result.appendChild(p);
        [[now.added, "plus", "would appear"], [now.gone, "minus", "would go"]].forEach(function (g) {
          if (!g[0].length) return;
          var ul = el("ul", g[1]);
          g[0].slice(0, 5).forEach(function (t) { ul.appendChild(el("li", "", t)); });
          if (g[0].length > 5) ul.appendChild(el("li", "rest", g[0].length - 5 + " more " + g[2]));
          result.appendChild(ul);
        });
      }
      again.textContent = "";
      if (now.old_scores) add(again, el("p", "quiet", count(now.old_scores, "recent item was", "recent items were") + " scored with other wording, so the preview below may be off."),
        button("btn", "Score " + (now.old_scores === 1 ? "it" : "them") + " again", function (e) {
          var b = e.currentTarget, mine = ++asked;
          clearTimeout(timer);
          b.disabled = true; b.textContent = "Scoring…";
          send("/stream/score", payload(row, body, d)).then(function (out) {
            if (mine !== asked) return changed();
            draw(out);
            add(again, el("p", "quiet", "Scored again for " + money(out.cost_usd) + (out.unanswered ? ". " + count(out.unanswered, "item") + " got no answer." : ".")));
          }).catch(function (error) { b.disabled = false; b.textContent = "Try again"; again.firstChild.textContent = "Couldn’t score: " + error.message; });
        }));
      var n = now.changes.length;
      if (n) drafts[row.list] = d; else { delete drafts[row.list]; reviewing = false; }
      review.textContent = "";
      review.hidden = !reviewing;
      now.changes.forEach(function (t) { review.appendChild(el("li", "", t)); });
      say.textContent = busy ? "Saving…" : n ? count(n, "change") + ", not saved" : saved ? "Saved" + (saved.revision ? " as version " + saved.revision + ". The next check uses it." : ".") : "";
      undo.hidden = !saved || n > 0;
      foot.classList.toggle("on", n > 0 || !!saved);
      discard.hidden = go.hidden = !n;
      go.disabled = busy;
      go.textContent = reviewing ? "Save" : "Review";
      plainly(reviewing);
    }
    function changed(wait) {
      clearTimeout(timer);
      go.disabled = true;
      timer = setTimeout(function () {
        var mine = ++asked;
        if (d.lines) d.leaves = d.lines.map(function (i) { return i.text; });
        send("/stream/preview", payload(row, body, d)).then(function (out) { if (mine === asked) draw(out); })
          .catch(function (error) {
            if (mine !== asked) return;
            drafts[row.list] = d;
            say.textContent = error.message;
            discard.hidden = false;
          });
      }, wait || 250);
    }
    var kept = !!drafts[row.list];
    draw(body);
    if (kept) { drafts[row.list] = d; changed(1); }
    if (strip && window.ResizeObserver) new ResizeObserver(function () { if (strip.isConnected && strip.clientWidth !== Number((strip.getAttribute("viewBox") || "0 0 0").split(" ")[2])) drawStrip(body.items); }).observe(strip);
  }
  byId("add-stream").addEventListener("click", function () {
    handOff("Explore a new stream for my Attention Diet feed (run " + host.run + "): ", "Copied for your agent. Paste it into your agent chat and say what you’re curious about.");
  });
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
    plainly(false);
    fetch("/contract").then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (body) {
      streams(body);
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
      byId("add-stream").hidden = !body.lists.length;
    }).catch(function () { sub.textContent = "Couldn’t load the contract. Open the view again to retry."; });
  }
