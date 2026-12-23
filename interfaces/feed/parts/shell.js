(function () {
  "use strict";
  // The page contract: everything is rendered from the data block. data.feed is the ranked list,
  // data.host says what this page's host can do (labels: "server", "db" or "export"; states; refresh).
  var data = JSON.parse(document.getElementById("attention-data").textContent);
  var items = data.feed || [], host = data.host || {};

  var FIRST = 25, STEP = 15;
  function byId(id) { return document.getElementById(id); }
  var feed = byId("feed"), more = byId("more"), end = byId("end");

  // Fixed drawings from this file. Everything that comes from a source is set with textContent.
  function svg(d) { return '<svg class="ic" viewBox="0 0 24 24">' + d + "</svg>"; }
  var ICON = {
    plus: svg('<path d="M12 5v14M5 12h14"/>'),
    minus: svg('<path d="M5 12h14"/>'),
    comment: svg('<path d="M20.5 11.5a8 8 0 0 1-8.2 8 8.6 8.6 0 0 1-3.6-.8L3.5 20.5l1.7-4.9a8 8 0 1 1 15.3-4.1z"/>'),
    why: svg('<circle cx="12" cy="12" r="9"/><path d="M9.4 9.3a2.7 2.7 0 0 1 5.2 1c0 1.8-2.6 2.3-2.6 3.9M12 17h.01"/>'),
    open: svg('<path d="M14 4h6v6M20 4l-9 9M18 13.5V18a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4.5"/>'),
    rate: svg('<path d="M12 4v8M8 8h8M8 18h8"/>'),
    copy: svg('<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M15 9V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h3"/>'),
    up: svg('<path d="M12 4.5 19 12h-4v7.5H9V12H5z"/>'),
    star: svg('<path d="m12 3.5 2.6 5.4 5.9.8-4.3 4.1 1 5.800-5.200-2.800-5.200 2.800 1-5.800-4.300-4.100 5.900-.800z"/>'),
    mail: svg('<rect x="3" y="5.5" width="18" height="13" rx="2"/><path d="m3.5 7.5 8.5 6 8.5-6"/>'),
    rss: svg('<path d="M5 11a8 8 0 0 1 8 8M5 4.5A14.5 14.5 0 0 1 19.5 19"/><circle cx="6" cy="18" r="1.2" fill="currentColor"/>'),
    globe: svg('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a13.5 13.5 0 0 1 0 18M12 3a13.5 13.5 0 0 0 0 18"/>'),
    paper: svg('<path d="M7 3.5h7l4 4v13H7zM14 3.5v4h4M10 12.5h5M10 16h5"/>'),
    play: svg('<path d="M9 6.5 18.5 12 9 17.5z"/>'),
    bigplay: '<svg viewBox="0 0 24 24"><path d="M8 5.5 19 12 8 18.5z"/></svg>',
    github: '<svg viewBox="0 0 16 16"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z"/></svg>'
  };

  function site(u) { try { return new URL(u).hostname.replace(/^www\./, ""); } catch (e) { return ""; } }
  function sender(a) { return String(a || "").replace(/\s*<[^>]*>\s*/, "").trim(); }
  function source(it) {
    var h = site(it.url);
    switch (it.service) {
      case "gmail":
        return it.needs_you
          ? { cls: "av-mail", glyph: ICON.mail, name: sender(it.author), by: it.section, need: true }
          : { cls: "av-news", glyph: ICON.mail, name: sender(it.author), by: it.section };
      case "reddit":
        return { cls: "av-reddit", text: "r/", name: String(it.section || "Reddit").replace(/^From\s+/, ""), by: it.author ? "u/" + it.author : "" };
      case "huggingface":
        return { cls: "av-huggingface", glyph: ICON.paper, name: it.section || "Papers", by: it.author };
      case "github":
        return { cls: "av-github", glyph: ICON.github, name: "GitHub", by: it.author };
      case "youtube":
        return { cls: "av-youtube", glyph: ICON.play, name: it.author || "YouTube", by: "YouTube" };
      case "feed":
        if (h === "news.google.com" && it.author) return { cls: "av-feed", glyph: ICON.rss, name: it.author, by: "via Google News" };
        return { cls: "av-feed", glyph: ICON.rss, name: h || it.section, by: it.author };
      default:
        return { cls: "av-web", glyph: ICON.globe, name: h || it.author || it.section, by: it.section };
    }
  }
  function age(it, plain) {
    var at = Date.parse(it.published || "");
    if (isNaN(at)) return "no date";  // when it was found says nothing about how old it is
    var h = (Date.now() - at) / 3600000;
    if (!plain && h < 1) return "now";
    if (!plain && h < 24) return Math.round(h) + "h";
    if (!plain && h < 24 * 7) return Math.round(h / 24) + "d";
    var d = new Date(at), thisYear = d.getFullYear() === new Date().getFullYear();
    return d.toLocaleDateString([], thisYear ? { day: "numeric", month: "short" } : plain ? { day: "numeric", month: "short", year: "numeric" } : { month: "short", year: "numeric" });
  }
  function num(n) {
    if (n >= 1000) return (n / 1000).toFixed(n >= 10000 ? 0 : 1).replace(/\.0/, "") + "K";
    return String(n);
  }
  function why(it) {  // a sentence already (views.plainly)
    return String(it.reason || "");
  }

  function inWords(factor) {
    var names = { relevance: "how well it fits", originality: "first-hand", "information gain": "adds something new", "stream engagement": "read by many" };
    return String(factor).replace(/^(relevance|originality|information gain|stream engagement) (\d(?:\.\d+)?)/, function (_, name, n) {
      return names[name] + ", " + Math.round(n * 100) + " of 100";
    });
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  function add(parent) {
    for (var i = 1; i < arguments.length; i++) if (arguments[i]) parent.appendChild(arguments[i]);
    return parent;
  }

  var toast = byId("toast"), toastTimer = 0;
  function tell(text, stay) {
    clearTimeout(toastTimer);
    toast.textContent = text;
    toast.classList.add("on");
    if (toast.showPopover) { try { toast.hidePopover(); } catch (e) {} toast.showPopover(); }  // above an open picker
    toastTimer = setTimeout(function () {
      toast.classList.remove("on");
      if (toast.hidePopover) try { toast.hidePopover(); } catch (e) {}
    }, stay ? 12000 : 3200);
  }
  // Explicit copy actions only. Refresh uses the local server.
  function handOff(text, done) {
    function shown() { tell("Couldn’t copy. Select it here: " + text, true); }
    if (!navigator.clipboard) { shown(); return; }
    navigator.clipboard.writeText(text).then(function () { tell(done || "Copied for your agent. Paste it into your agent chat."); }, shown);
  }

  // What a theme may arrange: which controls show and in which order, and what a story's row holds.
  var CONTROLS = ["hide", "feed", "divider", "sources", "refresh", "divider", "contract", "usage", "divider", "theme"];
  var ACTIONS = ["rate", "why", "open", "copy"];
  var actionOrder;
  var roomy = window.matchMedia("(min-width: 1080px)");  // room for the name of every control beside its icon
  function arrangePost(post) {
    var acts = post.querySelector(".acts");
    if (!acts) return;
    Array.prototype.forEach.call(acts.children, function (node) { node.dataset.off = "1"; });
    (actionOrder || ACTIONS).forEach(function (name) {
      var node = acts.querySelector('[data-a="' + name + '"]');
      if (!node) return;
      delete node.dataset.off;
      acts.appendChild(node);
    });
  }
  function arrange(design) {
    var root = document.documentElement, rail = document.querySelector(".rail"), want = design.arrange || {};
    root.dataset.sidebar = want.sidebar || "left";
    root.dataset.labels = want.labels || (roomy.matches ? "always" : "hover");
    root.dataset.actionLabels = want.action_labels || "both";
    root.dataset.dates = want.dates || "age";
    document.querySelectorAll(".age").forEach(function (time) { time.textContent = time.dataset[root.dataset.dates]; });
    root.dataset.figures = want.figures || "row";
    rail.querySelectorAll(".rule").forEach(function (rule) { rule.remove(); });
    rail.querySelectorAll("[data-control]").forEach(function (node) { node.dataset.off = "1"; });
    (want.controls || CONTROLS).forEach(function (name) {
      if (name === "divider") {
        var rule = el("span", "rule");
        rule.setAttribute("aria-hidden", "true");
        rail.appendChild(rule);
        return;
      }
      var node = rail.querySelector('[data-control="' + name + '"]');
      if (!node) return;
      delete node.dataset.off;
      rail.appendChild(node);
    });
    actionOrder = want.actions || ACTIONS;
    document.querySelectorAll(".post").forEach(arrangePost);
    byId("theme-css").textContent = design.css || "";
  }

  // The shell owns the DOM and every action. A theme only selects known styles.
  (function appearance() {
    var root = document.documentElement, system = window.matchMedia("(prefers-color-scheme: dark)");
    var override = new URLSearchParams(location.hash.slice(1)).get("theme");
    function mode(value) { return value === "system" ? (system.matches ? "dark" : "light") : value; }
    var raw = byId("appearance-data").textContent.trim();
    // Older hosts can still serve the template without supplying a theme library.
    if (raw.charAt(0) !== "{") { root.dataset.theme = mode(override || "system"); return; }
    var library = JSON.parse(raw), picker = byId("theme-picker"), choices = byId("theme-choices");
    var status = byId("theme-status"), trigger = byId("choose-theme"), submit = picker.querySelector("[type=submit]");
    var fonts = { system: "var(--sans)", serif: 'Georgia, "Times New Roman", serif',
                  mono: "var(--mono)", humanist: '"Avenir Next", "Trebuchet MS", sans-serif' };
    var SYSTEM = getComputedStyle(root).getPropertyValue("--sans");
    var saved = { id: library.id, mode: /^(light|dark)$/.test(override) ? override : library.mode };
    var draft = saved;

    function paint(choice) {
      var design = library.items.find(function (item) { return item.id === choice.id; }) || library.items[0];
      var layout = design.layout, type = design.type, scheme = mode(choice.mode), colors = design[scheme];
      // Keep the story under the reader's eyes in place when type or row heights change.
      var anchor = window.scrollY && document.elementsFromPoint(innerWidth / 2, 1).find(function (node) {
        return node.classList.contains("post");
      });
      var top = anchor && anchor.getBoundingClientRect().top;
      root.dataset.theme = scheme;
      root.dataset.avatar = layout.avatar;
      root.dataset.media = layout.media;
      root.dataset.actions = layout.actions;
      root.dataset.metadata = type.metadata;
      root.toggleAttribute("data-everywhere", !!type.everywhere);
      if (type.everywhere && type.font !== "system") root.style.setProperty("--sans", fonts[type.font]);
      else root.style.removeProperty("--sans");
      var vars = {
        bg: colors.background, text: colors.text, muted: colors.muted, line: colors.line, accent: colors.accent,
        "on-accent": colors.background, column: layout.width + "px", padding: layout.padding + "px",
        "media-radius": layout.radius + "px", "story-font": fonts[type.font], "story-size": type.size / 16 + "rem",
        "story-weight": type.weight, leading: type.lineHeight
      };
      Object.keys(vars).forEach(function (key) { root.style.setProperty("--" + key, vars[key]); });
      arrange(design);
      byId("theme-name").textContent = design.name;
      trigger.dataset.tip = "Theme · " + design.name;
      choices.querySelectorAll(".sample").forEach(function (sample, i) {
        var item = library.items[i], palette = item[scheme];
        sample.style.fontFamily = item.type.font === "system" ? SYSTEM : fonts[item.type.font];
        sample.style.fontWeight = item.type.weight;
        sample.style.backgroundColor = palette.background;
        sample.style.color = palette.text;
        sample.style.borderColor = palette.line;
        sample.style.boxShadow = "inset 3px 0 " + palette.accent;
      });
      if (anchor) window.scrollBy(0, anchor.getBoundingClientRect().top - top);
    }

    function populate() {
      choices.textContent = "";
      library.items.forEach(function (item) {
        var radio = el("input"), sample = el("span", "sample", "Aa");
        radio.type = "radio";
        radio.name = "design";
        radio.value = item.id;
        radio.checked = item.id === saved.id;
        radio.autofocus = radio.checked;
        sample.setAttribute("aria-hidden", "true");
        var name = el("span", "", item.name);
        if ((library.own || []).indexOf(item.id) !== -1) add(name, document.createTextNode(" "), el("small", "", "· yours"));
        choices.appendChild(add(el("label"), radio, sample, name));
      });
      picker.elements.mode.value = saved.mode;
      status.textContent = library.skipped ? "Some theme files could not be loaded." :
        host.preview ? "Changes last for this preview." : "";
      paint(saved);
    }

    paint(saved);
    system.addEventListener("change", function () { if (draft.mode === "system") paint(draft); });
    roomy.addEventListener("change", function () { paint(draft); });
    if (!picker.showPopover) return;
    picker.hidden = trigger.hidden = false;
    picker.addEventListener("beforetoggle", function (event) {
      if (event.newState === "closed") { draft = saved; paint(saved); return; }
      populate();
      // Pick up agent edits without reloading the feed or losing a comment.
      if (host.labels === "server") fetch("/themes").then(function (response) {
        if (!response.ok) throw new Error();
        return response.json();
      }).then(function (latest) {
        if (!picker.matches(":popover-open") || draft !== saved || JSON.stringify(latest) === JSON.stringify(library)) return;
        library = latest;
        saved = draft = { id: latest.id, mode: latest.mode };
        populate();
        choices.querySelector(":checked").focus();
      }).catch(function () { status.textContent = "Couldn’t reload themes. Reopen to retry."; });
    });
    // A new design is made by the reader's agent (the compose skill): the page hands over the request.
    var fresh = byId("new-theme");
    fresh.hidden = host.labels !== "server";
    fresh.addEventListener("click", function () {
      var from = library.items.find(function (item) { return item.id === draft.id; }) || library.items[0];
      handOff("Make a new Attention Diet feed theme, starting from " + from.name +
        ". Ask me what it should look like, show it on a sample feed, and apply it when I say so.",
        "Copied for your agent. Paste it into your agent chat and describe the look.");
    });
    picker.addEventListener("change", function () {
      draft = { id: picker.elements.design.value, mode: picker.elements.mode.value };
      paint(draft);
    });
    picker.addEventListener("submit", function (event) {
      event.preventDefault();
      var choice = draft;
      function apply() {
        saved = draft = choice;
        library.id = choice.id;
        library.mode = choice.mode;
        picker.hidePopover();
        paint(saved);
      }
      if (host.labels !== "server") { apply(); return; }
      submit.disabled = true;
      fetch("/theme", {
        method: "POST", headers: { "Content-Type": "application/json", "X-Attention-Token": host.token },
        body: JSON.stringify(choice)
      }).then(function (response) {
        if (!response.ok) throw new Error();
        apply();
      }).catch(function () {
        status.textContent = "Couldn’t save. Try again or cancel to restore your theme.";
      }).finally(function () { submit.disabled = false; });
    });
  })();

  function link(node, url) {
    if (typeof url !== "string" || url.indexOf("https://") !== 0) return null;
    node.href = url;
    node.target = "_blank";
    node.rel = "noopener noreferrer";
    return node;
  }
  function act(name, label, icon, tag, text) {
    var b = el(tag || "button", "act");
    b.dataset.a = name;
    if (!tag && name !== "copy" && name !== "rate") b.setAttribute("aria-pressed", "false");
    if (name === "rate") b.setAttribute("aria-expanded", "false");
    b.setAttribute("aria-label", label);
    b.title = label;
    b.innerHTML = icon;
    if (text) b.appendChild(el("span", "", text));
    return b;
  }
  function fig(icon, text) {
    var s = el("span");
    if (icon) s.innerHTML = icon;
    s.appendChild(document.createTextNode(text));
    return s;
  }
  function figures(it) {
    var row = el("div", "figs");
    if (it.stars != null) row.appendChild(fig(ICON.star, num(it.stars)));
    else if (it.likes != null) {
      row.appendChild(fig(ICON.up, num(it.likes)));
      if (it.service === "reddit" && it.comments) row.appendChild(fig(ICON.comment, num(it.comments)));
    }
    return row.childNodes.length ? row : null;
  }
  function media(it) {
    if (typeof it.image !== "string" || it.image.indexOf("https://") !== 0) return null;
    var box = el("a", "media" + (it.service === "github" ? " wide" : it.service === "huggingface" ? " paper" : ""));
    if (!link(box, it.url)) box = el("div", box.className);
    var img = el("img");
    img.loading = "lazy";
    img.alt = "";
    img.referrerPolicy = "no-referrer";
    img.addEventListener("error", function () { box.remove(); });
    img.src = it.image;
    box.appendChild(img);
    if (it.service === "youtube") { var play = el("span", "play"); play.innerHTML = ICON.bigplay; box.appendChild(play); }
    return box;
  }
  function reveal(name, child) {
    var outer = el("div", "reveal"), inner = el("div");
    outer.dataset.p = name;
    inner.appendChild(child);
    outer.appendChild(inner);
    return outer;
  }

  // What the host can save. On the server every label is one POST, written to labels.jsonl at once.
  // On an Artifact every label is one document in the page's database, as on plugin:feedback-artifact.
  var labels = null;
  if (host.labels === "server") {
    labels = function (it, label, comment) {
      return fetch("/labels", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Attention-Token": host.token },
        body: JSON.stringify({ key: it.key, list: it.list, run: it.run, label: label, comment: comment || null })
      }).then(function (r) { if (!r.ok) throw new Error(String(r.status)); });
    };
  } else if (host.labels === "db" && typeof claude !== "undefined" && claude.use) {
    var docId = function (it) { return (it.run + "--" + it.key).replace(/[^A-Za-z0-9_-]/g, "_").slice(0, 300); };
    var db = claude.use("db").then(function (handle) {
      if (!handle) throw new Error("no database here");
      return handle;
    });
    labels = function (it, label, comment) {
      return db.then(function (handle) {
        var ref = handle.collection("labels").doc(docId(it));
        if (label === "clear") return ref.delete();
        return ref.set({ key: it.key, list: it.list, run: it.run, label: label, comment: comment || null, at: new Date().toISOString() });
      });
    };
    db.then(function (handle) {  // the marks saved earlier, onto the posts that are already on the page
      return handle.collection("labels").where("run", "==", data.run).get();
    }).then(function (snap) {
      var saved = {};
      snap.docs.forEach(function (d) { var row = d.data(); if (row && row.key) saved[row.key] = row; });
      items.forEach(function (it) {
        if (!saved[it.key]) return;
        it.label = saved[it.key].label;
        it.comment = saved[it.key].comment || null;
      });
      Array.prototype.forEach.call(feed.querySelectorAll(".post"), function (post) { if (!post.item.needs_you) show(post); });
    }).catch(function () {});
  }

  var RATE = "Rate this story. Your rules change only when you agree";
  function show(post) {
    var it = post.item, q = function (a) { return post.querySelector('.act[data-a="' + a + '"]'); };
    post.classList.toggle("less", it.label === "dislike");
    if (q("plus")) q("plus").setAttribute("aria-pressed", String(it.label === "like"));
    if (q("minus")) q("minus").setAttribute("aria-pressed", String(it.label === "dislike"));
    var rate = q("rate"), note = post.querySelector(".note");
    if (rate) {  // the row shows the mark; the comment belongs to a mark
      rate.dataset.mark = it.label || "";
      rate.innerHTML = it.label === "like" ? ICON.plus : it.label === "dislike" ? ICON.minus : ICON.rate;
      rate.appendChild(el("span", "", it.label ? "Rated" : "Rate"));
      var said = it.label ? "Rated: " + (it.label === "like" ? "more" : "less") + " like this" : RATE;
      rate.setAttribute("aria-label", said);
      rate.title = said;
      note.hidden = !it.label;
      note.value = it.comment || "";
      note.classList.toggle("saved", !!it.comment);
    }
  }

  // What an agent needs to pick a story up in another thread: what it is, where it is from, and why it is here.
  function copyItem(it) {
    var s = source(it), lines = [it.title];
    if (it.original && it.original !== it.title) lines.push(it.original);
    lines.push("Source: " + [s.name, s.by, String(it.published || it.found || "").slice(0, 10)].filter(Boolean).join(" · "));
    if (it.url) lines.push("Link: " + it.url);
    var reception = it.stars != null ? num(it.stars) + " stars" :
      it.likes != null ? num(it.likes) + " upvotes" + (it.comments ? ", " + num(it.comments) + " comments" : "") : "";
    if (reception) lines.push("Reception: " + reception);
    lines.push("From my Attention Diet feed, section “" + it.section + "”." + (it.reason ? " Kept because: " + why(it) : ""));
    var text = String(it.text || "").trim();
    if (text && text !== it.title) lines.push("", text.length > 600 ? text.slice(0, 600).replace(/\s+\S*$/, "") + "…" : text);
    handOff(lines.join("\n"), "Copied. Paste it into any agent to pick this story up.");
  }

  function others(it) {  // the other reports of the same event, folded under this one
    var list = it.alternatives || [], fresh = list.filter(function (o) { return o.fresh; }).length;
    if (!list.length) return null;
    var box = el("details", "others"), rows = el("ul", "");
    add(box, el("summary", "", list.length + " more on this" + (fresh && !it.fresh ? " · " + fresh + " new" : "")), rows);
    list.forEach(function (o) {
      var url = String(o.url || "").indexOf("https://") === 0 ? o.url : null;
      add(rows, add(el("li", ""), url ? link(el("a", "", o.title), url) : el("span", "", o.title),
        el("small", "", [o.update && "Update", o.section || o.author, (o.published || o.found) && age(o)].filter(Boolean).join(" · "))));
    });
    box.dataset.part = "others";
    return box;
  }

  function render(it) {
    var s = source(it), post = el("article", "post" + (it.needs_you ? " needs" : ""));
    var avatar = el("div", "avatar " + s.cls, s.text);
    if (s.glyph) avatar.innerHTML = s.glyph;
    var head = add(el("div", "head"), el("span", "src", s.name), el("span", "by" + (s.need ? " need" : ""), s.by));
    var when = age(it);
    if (when) {
      var time = el("time", "age", when);
      time.dataset.age = when;
      time.dataset.date = age(it, true);
      if (document.documentElement.dataset.dates === "date") time.textContent = time.dataset.date;
      time.title = String(it.published || it.found || "").slice(0, 16).replace("T", " ");
      add(head, el("span", "sep", "·"), time);
    }
    if (it.fresh) {  // an older story is new to the reader, not new in the world
      var older = it.published && Date.now() - new Date(it.published) > 3 * 86400000;
      add(head, el("span", "fresh", older ? "New to you" : "New"));
    }
    var body = add(el("div", "body"), head, el("p", "text", it.title));
    if (it.excerpt) {
      var under = add(body, el("p", "title", it.excerpt)).lastChild;
      if (it.written) under.insertBefore(el("span", "by-agent", "Your agent: "), under.firstChild);
    }
    add(body, media(it), others(it), it.needs_you ? figures(it) : null);
    if (it.needs_you) {
      var btns = add(el("div", "btns"), link(el("a", "btn primary", "Open"), it.url));
      if (host.states) {
        [["snoozed", "Snooze"], ["done", "Done"], ["dismissed", "Dismiss"]].forEach(function (pair) {
          var b = el("button", "btn", pair[1]);
          b.dataset.r = pair[0];
          btns.appendChild(b);
        });
      }
      if (btns.childNodes.length) body.appendChild(btns);
    } else {
      var actions = el("div", "actions"), acts = el("div", "acts");
      add(actions, figures(it), acts);
      if (labels && it.labels) {
        var note = el("input", "note");
        note.type = "text";
        note.placeholder = "Say why, if you like";
        note.maxLength = 500;
        note.setAttribute("aria-label", "Comment");
        note.setAttribute("enterkeyhint", "done");
        acts.appendChild(act("rate", RATE, ICON.rate, null, "Rate"));
        var rating = reveal("rate", add(el("div", "pad"),
          add(el("div", "marks"), act("plus", "More like this", ICON.plus, null, "More like this"),
              act("minus", "Less like this", ICON.minus, null, "Less like this")), note));
      }
      if (it.reason || (it.why_factors && it.why_factors.length)) {
        acts.appendChild(act("why", "Why this is here", ICON.why, null, "Why"));
        var because = el("div", "whytext", it.reason ? why(it) : "Ranked by personal value.");
        if (it.why_factors && it.why_factors.length) {
          because.appendChild(el("small", "", "What put it at this place: " + it.why_factors.map(inWords).join(" · ")));
        }
        if (it.score != null) because.appendChild(el("small", "", "How sure the filter is: " + Math.round(it.score * 100) + " of 100"));
        if (it.updates && it.updates.length) {
          it.updates.forEach(function (u) {
            var row = el("small", "", "Update: ");
            var label = u.title || "Follow-up";
            row.appendChild(u.url && String(u.url).indexOf("https://") === 0
              ? link(el("a", "", label), u.url) : el("span", "", label));
            because.appendChild(row);
          });
        }
        var reason = reveal("why", because);
      }
      add(acts, link(act("open", "Open the source", ICON.open, "a", "Open"), it.url));
      acts.appendChild(act("copy", "Copy for an agent", ICON.copy, null, "Copy"));
      add(body, actions, rating, reason);  // a panel opens under the row whose button opened it
    }
    add(post, avatar, body);
    post.dataset.part = "story";  // names a theme's CSS may rely on
    post.dataset.service = it.service || "";
    [[".head", "source"], [".text", "title"], [".title", "detail"], [".media", "media"], [".figs", "figures"], [".actions", "actions"]]
      .forEach(function (pair) { var node = post.querySelector(pair[0]); if (node) node.dataset.part = pair[1]; });
    post.querySelectorAll(".reveal").forEach(function (node) { node.dataset.part = "panel"; });
    arrangePost(post);
    post.item = it;
    post.classList.toggle("off", filtered(it));
    show(post);
    return post;
  }

  // ---- the column: a collapsed list of requests, then the ranked posts a screen at a time
  var requests = byId("requests"), pins = byId("pins"), ranked = byId("ranked");
  var needs = items.filter(function (it) { return it.needs_you; });
  var queue = items.filter(function (it) { return !it.needs_you; });
  var shown = 0;

  // ---- source filter: the reader ticks services; none ticked shows every source. It lasts until the page reloads.
  var SERVICE = { gmail: "Gmail", reddit: "Reddit", huggingface: "Hugging Face", github: "GitHub", youtube: "YouTube",
                  feed: "RSS", web: "Web", x: "X", arxiv: "arXiv" };
  var picked = {};
  function serviceName(s) { return SERVICE[s] || (s ? s.charAt(0).toUpperCase() + s.slice(1) : "Other"); }
  function sourceName(row) { return row.label || serviceName(row.service); }  // Parallel and Exa, where the service only says Web
  function filtered(it) { return Object.keys(picked).length > 0 && !picked[it.service || ""]; }

  function updateRequests() {
    var count = pins.querySelectorAll(".post:not(.off)").length;
    byId("request-count").textContent = count;
    requests.hidden = !count;
    if (!count) requests.open = false;
  }

  // ---- what is new comes first; a line says where the stories of the last look begin, and can fold them away
  var firstOld = host.looked && queue.length ? queue.findIndex(function (it) { return !it.fresh; }) : -1;
  function divider() {
    var d = new Date(host.looked), today = d.toDateString() === new Date().toDateString();
    var when = (today ? "" : d.toLocaleDateString([], { day: "numeric", month: "short" }) + ", ") + d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    var line = el("div", "since"), fold = el("button", "", "Hide them");
    line.dataset.part = "since";
    fold.type = "button";
    function set(off) {
      ranked.classList.toggle("only-new", off);
      fold.textContent = off ? "Show them" : "Hide them";
      fold.setAttribute("aria-expanded", String(!off));
    }
    set(!!host.fold);
    fold.addEventListener("click", function () {  // the choice stays for the next visit
      set(!ranked.classList.contains("only-new"));
      if (host.labels === "server") fetch("/prefs", { method: "POST", headers: { "Content-Type": "application/json", "X-Attention-Token": host.token },
        body: JSON.stringify({ fold: ranked.classList.contains("only-new") ? "on" : "off" }) }).catch(function () {});
    });
    return add(line, el("span", "", (firstOld ? "Already here when you looked at " : "Nothing new since you looked at ") + when), fold);
  }

  function append(n) {
    var frag = document.createDocumentFragment();
    queue.slice(shown, shown + n).forEach(function (it, i) {
      if (shown + i === firstOld) frag.appendChild(divider());
      frag.appendChild(render(it));
    });
    shown = Math.min(queue.length, shown + n);
    ranked.appendChild(frag);
    if (shown >= queue.length) { more.hidden = true; end.hidden = false; io.disconnect(); }
  }
  var io = new IntersectionObserver(function (entries) {
    if (!entries[0].isIntersecting || shown >= queue.length) return;
    append(STEP);
    if (shown < queue.length) { io.unobserve(more); io.observe(more); }
  }, { rootMargin: "600px" });

  needs.forEach(function (it) { pins.appendChild(render(it)); });
  updateRequests();
  append(FIRST);
  if (shown < queue.length) io.observe(more);

  // ---- what needs you: snoozed until tomorrow morning, done or dismissed. The card leaves once the host has saved it.
  var EASE = "cubic-bezier(0.2, 0.8, 0.2, 1)";
  function reduce() { return window.matchMedia("(prefers-reduced-motion: reduce)").matches; }
  function leave(post, how) {
    post.style.pointerEvents = "none";
    var cs = getComputedStyle(post), h = post.offsetHeight;
    var shift = how === "dismissed" ? "translateX(-48px)" : how === "snoozed" ? "translateX(48px)" : "scale(0.97)";
    var a = post.animate([
      { height: h + "px", paddingTop: cs.paddingTop, paddingBottom: cs.paddingBottom, opacity: 1, transform: "none" },
      { height: h + "px", paddingTop: cs.paddingTop, paddingBottom: cs.paddingBottom, opacity: 0, transform: shift, offset: 0.45 },
      { height: "0px", paddingTop: "0px", paddingBottom: "0px", opacity: 0, transform: shift }
    ], { duration: reduce() ? 1 : 380, easing: EASE, fill: "forwards" });
    a.onfinish = function () {
      post.remove();
      updateRequests();
    };
  }
  function tomorrowMorning() {
    var d = new Date();
    d.setDate(d.getDate() + 1);
    d.setHours(7, 0, 0, 0);
    return d.toISOString();
  }
  function setState(post, state) {
    if (post.dataset.leaving) return;
    post.dataset.leaving = "1";
    post.classList.remove("unsaved");
    fetch("/state", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Attention-Token": host.token },
      body: JSON.stringify({ key: post.item.key, state: state, until: state === "snoozed" ? tomorrowMorning() : null })
    }).then(function (r) {
      if (!r.ok) throw new Error(String(r.status));
      items = items.filter(function (it) { return it !== post.item; });
      if (state === "snoozed") forget(post.item.key);  // it comes back when its time is up
      leave(post, state);
      status();
    }).catch(function () {
      delete post.dataset.leaving;
      post.classList.add("unsaved");
      tell(UNSAVED);
    });
  }

  // ---- marks, comments and the reason
  function mark(post, b, label) {
    var it = post.item, before = { label: it.label, comment: it.comment };
    it.label = it.label === label ? null : label;  // the same click again withdraws the mark
    if (!it.label) it.comment = null;
    show(post);
    if (it.label) { b.classList.remove("pop"); void b.offsetWidth; b.classList.add("pop"); }
    keep(post, before);
  }
  var UNSAVED = "Couldn’t save. Is the feed still running?", explained = false;
  function keep(post, before) {
    var it = post.item, label = it.label, comment = it.comment;
    post.classList.remove("unsaved");
    it.saved = it.saved || before;
    // One after another: a reason and a mark given in one click must arrive in that order.
    var mine = it.saving = (it.saving || Promise.resolve()).then(function () {
      return labels({ key: it.key, list: it.list, run: it.run }, label || "clear", comment);
    }).then(function () {
      it.saved = { label: label, comment: comment };
      if (label && !explained) { explained = true; tell("Saved. Your rules change only when you agree."); }
    }).catch(function () {  // the mark stays only when it was saved
      tell(UNSAVED);
      if (it.saving !== mine) return;
      it.label = it.saved.label;
      it.comment = it.saved.comment;
      show(post);
      post.classList.add("unsaved");
      if (it.label && comment && comment !== it.comment) {  // what was typed is not lost
        post.querySelector(".note").value = comment;
        post.querySelector('.reveal[data-p="rate"]').classList.add("on");
      }
    });
  }
  function saveNote(post, input) {
    var it = post.item, before = { label: it.label, comment: it.comment }, text = input.value.trim() || null;
    if (!it.label || text === (it.comment || null)) return;
    it.comment = text;
    keep(post, before);
    input.classList.toggle("saved", !!text);
  }
  feed.addEventListener("change", function (e) {  // also when the reader clicks elsewhere
    if (e.target.matches(".note")) saveNote(e.target.closest(".post"), e.target);
  });
  feed.addEventListener("click", function (e) {
    var r = e.target.closest("button[data-r]");
    if (r) { setState(r.closest(".post"), r.dataset.r); return; }
    var b = e.target.closest("button.act");
    if (!b) return;
    var post = b.closest(".post"), a = b.dataset.a;
    if (a === "plus" || a === "minus") {
      mark(post, b, a === "plus" ? "like" : "dislike");
    } else if (a === "why") {
      var on = b.getAttribute("aria-pressed") !== "true";
      b.setAttribute("aria-pressed", String(on));
      post.querySelector('.reveal[data-p="why"]').classList.toggle("on", on);
    } else if (a === "rate") {
      b.setAttribute("aria-expanded", String(post.querySelector('.reveal[data-p="rate"]').classList.toggle("on")));
    } else if (a === "copy") {
      copyItem(post.item);
    }
  });
  feed.addEventListener("keydown", function (e) {
    var input = e.target.closest && e.target.closest(".note");
    if (!input || (e.key !== "Enter" && e.key !== "Escape")) return;
    var post = input.closest(".post");
    if (e.key === "Enter") saveNote(post, input);
    show(post);
    post.querySelector('.reveal[data-p="rate"]').classList.remove("on");
    post.querySelector('.act[data-a="rate"]').setAttribute("aria-expanded", "false");
    input.blur();
  });

  // ---- rail: the feed, the Attention Contract, Usage
  var places = {};  // where the reader was in each view; the same view's button again goes to its top
  document.querySelector(".rail").addEventListener("click", function (e) {
    var b = e.target.closest("button[data-view]");
    if (!b) return;
    var before = document.body.dataset.view;
    places[before] = window.scrollY;
    document.querySelectorAll(".rail button[data-view]").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
    document.body.dataset.view = b.dataset.view;
    if (b.dataset.view === "usage") usage();
    if (b.dataset.view === "contract") contractView();
    window.scrollTo({ top: b.dataset.view === before ? 0 : places[b.dataset.view] || 0 });
  });

