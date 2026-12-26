  // ---- new items: the page asks its host for the feed again and holds what it does not have yet behind "N new"
  var pill = byId("pill"), col = document.querySelector(".col");
  var known = {}, held = [];
  items.forEach(function (it) { known[it.key] = true; });
  function otherReports(it) {  // another report of an event already on the page goes under its story; it is not a new one
    var old = items.concat(held).find(function (o) { return o.key === it.key; });
    if (!old || (old.alternatives || []).length === (it.alternatives || []).length) return;
    old.alternatives = it.alternatives;
    var post = Array.prototype.find.call(feed.querySelectorAll(".post"), function (node) { return node.item === old; });
    if (!post) return;
    var was = post.querySelector(".others"), now = others(old), before = post.querySelector(".actions");
    if (now && was) { now.open = was.open; was.replaceWith(now); } else if (now && before) before.before(now); else if (was) was.remove();
  }
  function forget(key) { delete known[key]; }
  function enter(post, delay) {
    var cs = getComputedStyle(post), h = post.offsetHeight;
    post.animate([
      { height: "0px", paddingTop: "0px", paddingBottom: "0px", opacity: 0 },
      { height: h + "px", paddingTop: cs.paddingTop, paddingBottom: cs.paddingBottom, opacity: 1 }
    ], { duration: reduce() ? 1 : 420, delay: delay, easing: EASE, fill: "backwards" });
    post.classList.add("flash");
    post.style.animationDelay = delay + "ms";
  }
  function take(block) {
    host = block.host || host;
    (block.feed || []).forEach(function (it) {
      if (known[it.key]) { otherReports(it); return; }
      known[it.key] = true;
      held.push(it);
    });
    if (held.length) {
      byId("pilltext").textContent = held.length + " new";
      pill.classList.remove("gone");
      col.classList.add("has-new");
    }
    updateRequests();
    tail();
  }
  // The server ends with the session that opened it. A page left open says so instead of looking up to date.
  var unanswered = 0;
  function answered(yes) {
    unanswered = yes ? 0 : unanswered + 1;
    byId("stopped").hidden = unanswered < 2;
    if (host.preview) byId("stopped").textContent = "This preview has closed.";
    if (unanswered === 1) setTimeout(poll, 3000);
  }
  function poll() {
    if (!host.labels || host.labels !== "server") return Promise.resolve();
    return fetch("/feed").then(function (r) { return r.ok ? r.json() : null; }).then(function (block) {
      answered(true);
      if (block) take(block);
    }, function () { answered(false); });
  }
  pill.addEventListener("click", function () {
    if (!held.length) return;
    pill.classList.add("gone");
    col.classList.remove("has-new");
    var top = pins.firstChild, below = ranked.firstChild;
    items = items.concat(held);
    var delay = 0, stagger = reduce() ? 0 : 60;
    held.forEach(function (it) {
      var post = render(it);
      if (it.needs_you) pins.insertBefore(post, top);
      else ranked.insertBefore(post, below);
      if (!it.needs_you || requests.open) {
        enter(post, delay);
        delay += stagger;
      }
    });
    updateRequests();
    held = [];
    status();
    window.scrollTo({ top: 0, behavior: reduce() ? "auto" : "smooth" });
  });
  if (host.labels === "server") {
    setInterval(poll, 60000);
    document.addEventListener("visibilitychange", function () { if (document.visibilityState === "visible") poll(); });
  }
  // The next look starts from this one, once the page was really on screen.
  function look() {
    if (document.visibilityState !== "visible") return;
    document.removeEventListener("visibilitychange", look);
    fetch("/look", { method: "POST", headers: { "Content-Type": "application/json", "X-Attention-Token": host.token || "" }, body: "{}" }).catch(function () {});
  }
  if (host.labels === "server" && !host.preview && !navigator.webdriver) { document.addEventListener("visibilitychange", look); look(); }  // an agent checking the page is not the reader looking

  // ---- the feed ends: when the sources were last checked, and Refresh where the host has it
  var refresh = byId("refresh");
  if (host.preview) {
    byId("preset").textContent = host.preview + " · Preview";
    byId("preview").hidden = false;
    if (host.copy) byId("preview").querySelector("p").textContent = "This is a copy of your feed to try things in. Nothing you press here reaches your real feed.";
    byId("closing").textContent = "End of preview";
  }
  function wasRead(row) { return row.status === "checked" || row.status === "unjudged"; }
  function notJudged() { return host.unjudged.items + (host.unjudged.items === 1 ? " story" : " stories") + " not judged"; }
  function tail() {
    var checked = Date.parse(host.last_checked || "");
    if (host.coverage) {
      var rows = host.coverage, now = rows.filter(function (row) { return row.current; });
      var ok = now.filter(wasRead).length;
      var incomplete = host.refresh_failed || rows.some(function (row) { return !wasRead(row); });
      byId("closing").textContent = host.unjudged ? notJudged() : incomplete ? "Some sites could not be read" :
        (items.length || held.length ? "You're all caught up" : "No new items");
      var runLabel = host.last_run_kind === "refresh" ? "in the last refresh" : "in the last run";
      byId("checked").textContent = host.refresh_failed ? "Refresh failed. Showing previous results." :
        ok + " of " + now.length + " sources read " + runLabel +
        (now.length < rows.length ? " · " + (rows.length - now.length) + " not part of it" : "") +
        (host.unjudged ? ". " + host.unjudged.why : "");
      byId("coverage").hidden = !rows.length;
      var sources = byId("sources");
      sources.textContent = "";
      rows.forEach(function (row) {
        var last = row.checked ? new Date(row.checked).toLocaleString() : "never";
        var detail = (row.status === "unjudged" ? "read, " + row.unjudged + " not judged" : row.status) + (row.reason ? " (" + row.reason + ")" : "") +
          (row.more ? " · it had more than one check takes, so the newest were read" : "");
        sources.appendChild(el("p", "", row.name + " (" + row.source + ") · " + detail + " · Last success " + last));
      });
    } else if (!isNaN(checked)) {
      var d = new Date(checked);
      byId("checked").textContent = "Sources last checked " +
        d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) + ", " +
        d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
    }
    status();
  }

  // ---- the sidebar's menus: which sources show, and Refresh with when the lists were last read
  var filter = byId("filter"), filterMenu = byId("filter-menu"), refreshMenu = byId("refresh-menu");
  var menus = [[filter, filterMenu], [refresh, refreshMenu]];
  function moment(ms) {
    var d = new Date(ms), time = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
    if (d.toDateString() === new Date().toDateString()) return time;
    return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) + ", " + time;
  }
  function status() {
    var checked = Date.parse(host.last_checked || ""), rows = host.coverage || [];
    var missed = rows.filter(function (row) { return !wasRead(row); }).length;
    var said = isNaN(checked) ? "" : "Checked " + moment(checked);
    var trouble = host.refresh_failed ? "Refresh failed" : host.unjudged ? notJudged() : missed ? missed + (missed === 1 ? " source" : " sources") + " not read" : "";
    byId("status-checked").textContent = said + (said && trouble ? " · " : "");
    byId("status-warn").textContent = trouble;
    byId("status-said").hidden = !said && !trouble;
    byId("refresh-dot").hidden = !trouble;
    refresh.hidden = !host.refresh && !rows.length;
    refresh.dataset.tip = "Refresh" + (trouble ? " · " + trouble : said ? " · " + said.toLowerCase() : "");
    refresh.setAttribute("aria-label", refresh.dataset.tip);
    filter.hidden = !items.length;
    var schedule = byId("schedule");
    byId("schedule-label").hidden = !host.schedule;
    if (host.schedule && !schedule.disabled) schedule.value = host.schedule;
    byId("schedule-summary").textContent = "Automatic refresh · " + schedule.selectedOptions[0].textContent;
    // A Refresh here leaves the agent's streams alone: a chat reads those, and that is not a fault.
    var agents = [], current = rows.filter(function (row) { return row.current; });
    rows.forEach(function (row) {
      var name = row.label || row.name;
      if (row.agent && (!row.current || !wasRead(row)) && agents.indexOf(name) < 0) agents.push(name);
    });
    refreshMenu.querySelector('[data-do="again"]').hidden = checking || !checkedAt;
    refreshMenu.querySelector('[data-do="copy"]').hidden = checking || !host.chat_refresh || !agents.length;
    if (!checking) {
      byId("check-result").textContent = host.refresh_failed ? "Refresh failed" :
        (held.length ? held.length + " new" : "No new stories") + " · " + current.filter(wasRead).length + " of " + current.length + " sources read";
      byId("check-detail").textContent = (host.unjudged ? notJudged() + ". " + host.unjudged.why + " " : "") + (agents.length ? "Read in your chat: " + agents.join(", ") + "." : "") +
        (missed || host.refresh_failed ? (agents.length ? " " : "") + "See source details for the last successful checks." :
          agents.length || host.unjudged ? "" : "Your feed is up to date.");
    }
    if (!filterMenu.hidden) drawFilter();
  }
  function beside(at, width, height) {  // where a panel opens for a control: away from the edge the controls sit on
    var side = window.innerWidth < 780 ? "top" : document.documentElement.dataset.sidebar || "left";
    var row = side === "top" || side === "bottom";
    var left = row ? at.left : side === "right" ? at.left - width - 8 : at.right + 8;
    var top = side === "top" ? at.bottom + 6 : side === "bottom" ? at.top - height - 6 : at.top;
    return { left: Math.max(12, Math.min(left, window.innerWidth - width - 12)),
             top: Math.max(8, Math.min(top, window.innerHeight - height - 12)) };
  }
  function place(button, menu) {
    var narrow = window.innerWidth < 780;
    menu.style.width = narrow ? window.innerWidth - 24 + "px" : "";
    var spot = beside(button.getBoundingClientRect(), menu.offsetWidth, menu.offsetHeight);
    menu.style.left = (narrow ? 12 : spot.left) + "px";
    menu.style.top = spot.top + "px";
  }
  function applyFilter() {
    if (Object.keys(picked).length && shown < queue.length) append(queue.length);
    feed.querySelectorAll(".post").forEach(function (post) { post.classList.toggle("off", filtered(post.item)); });
    updateRequests();
    var names = Object.keys(picked).map(serviceName);
    filter.dataset.tip = "Sources" + (names.length ? " · " + names.join(", ") : "");
    filter.setAttribute("aria-label", filter.dataset.tip);
    byId("filter-dot").hidden = !names.length;
  }
  function drawFilter() {
    var counts = {}, notes = {};
    items.forEach(function (it) { var s = it.service || ""; counts[s] = (counts[s] || 0) + 1; });
    (host.coverage || []).forEach(function (row) {
      var s = row.service || "";
      if (!(s in counts)) counts[s] = 0;
      if (row.status !== "checked") notes[s] = row.status === "unjudged" ? "not all judged" : row.status === "partial" ? "partly read" : row.status === "skipped" ? "skipped" : row.status === "unavailable" ? "unavailable" : "failed";
    });
    filterMenu.textContent = "";
    var all = el("button", "", "All sources");
    all.type = "button";
    all.setAttribute("aria-pressed", String(!Object.keys(picked).length));
    all.appendChild(el("span", "n", String(items.length)));
    all.addEventListener("click", function () { picked = {}; drawFilter(); applyFilter(); });
    add(filterMenu, all, el("hr"));
    Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a] || serviceName(a).localeCompare(serviceName(b)); }).forEach(function (s) {
      var box = el("input"), name = el("span", "", serviceName(s));
      box.type = "checkbox";
      box.checked = !!picked[s];
      box.disabled = !counts[s];
      if (notes[s]) add(name, document.createTextNode(" "), el("small", "", "· " + notes[s]));
      box.addEventListener("change", function () {
        if (box.checked) picked[s] = true; else delete picked[s];
        all.setAttribute("aria-pressed", String(!Object.keys(picked).length));
        applyFilter();
      });
      filterMenu.appendChild(add(el("label"), box, name, el("span", "n", String(counts[s]))));
    });
  }
  function closeMenus() {
    menus.forEach(function (pair) {
      pair[1].hidden = true;
      pair[0].setAttribute("aria-expanded", "false");
    });
  }
  menus.forEach(function (pair) {
    pair[0].addEventListener("click", function (e) {
      e.stopPropagation();
      var open = pair[1].hidden;
      closeMenus();
      if (open && pair[1] === filterMenu) drawFilter();
      pair[1].hidden = !open;
      pair[0].setAttribute("aria-expanded", String(open));
      if (open) {
        // Opening the menu checks the sources, but not twice in a row: a check can cost money and ask an agent.
        if (pair[0] === refresh && host.refresh && !(Date.now() - checkedAt < 120000)) startRefresh();
        place(pair[0], pair[1]);
      }
    });
  });
  window.addEventListener("scroll", function () { if (window.innerWidth < 780) closeMenus(); }, { passive: true });
  window.addEventListener("resize", closeMenus);
  document.addEventListener("click", function (e) { if (!e.target.closest(".menu")) closeMenus(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeMenus(); });
  function details() {  // the list of sources sits where the feed ends
    if (!end.offsetParent && document.body.dataset.view !== "feed") document.querySelector('.rail button[data-view="feed"]').click();
    if (shown < queue.length) append(queue.length);
    byId("coverage").open = true;
    end.scrollIntoView({ behavior: reduce() ? "auto" : "smooth", block: "center" });
  }
  refreshMenu.addEventListener("click", function (e) {
    var choice = e.target.closest("button[data-do]");
    if (!choice) return;
    if (choice.dataset.do === "again") { startRefresh(); return; }
    closeMenus();
    if (choice.dataset.do === "copy") handOff(host.chat_refresh, "Copied. Paste it into your agent chat to watch it search.");
    else details();
  });
  function writeRefresh(path, body) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Attention-Token": host.token }, body: JSON.stringify(body) })
      .then(function (r) { if (!r.ok && r.status !== 409) throw new Error(); return r.json(); });
  }
  byId("schedule").addEventListener("change", function () {
    var select = this;
    select.disabled = true;
    writeRefresh("/schedule", {mode: select.value}).then(function (saved) {
      host.schedule = saved.mode;
      tell(saved.mode === "off" ? "Automatic refresh off" : "Refresh schedule saved");
    }).catch(function () { tell("Couldn’t save the schedule."); }).finally(function () { select.disabled = false; status(); });
  });
  var checking = false, checkedAt = 0;  // when this page last saw a check finish
  function busy(message) {
    checking = true;
    refresh.classList.add("busy");
    refresh.setAttribute("aria-busy", "true");
    byId("check-result").textContent = message + "…";
    byId("check-detail").textContent = "You can keep reading while we check.";
    refreshMenu.querySelector('[data-do="copy"]').hidden = true;
    refreshMenu.querySelector('[data-do="again"]').hidden = true;
  }
  function stopChecking() {
    checking = false;
    refresh.classList.remove("busy");
    refresh.removeAttribute("aria-busy");
  }
  function failed() {
    stopChecking();
    byId("check-result").textContent = "Couldn’t check the feed";
    byId("check-detail").textContent = "If the feed has closed, say “open my feed” in your agent chat.";
    poll();
    tell(byId("check-result").textContent);
  }
  function watch() {
    fetch("/refresh").then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (state) {
      if (state.running) { busy(state.progress || "Checking sources"); setTimeout(watch, 1500); return; }
      return fetch("/feed").then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (block) {
        stopChecking();
        checkedAt = Date.now();
        take(block);
        if (refreshMenu.hidden) tell(byId("check-result").textContent);
        else place(refresh, refreshMenu);
      });
    }).catch(failed);
  }
  function startRefresh() {
    if (checking) return;
    busy("Refreshing your feed");
    writeRefresh("/refresh", {}).then(watch, failed);
  }

  // ---- the theme picker opens beside its button, not over the sidebar; on a phone it stays a sheet
  byId("theme-picker").addEventListener("toggle", function (e) {
    var picker = e.target, wide = window.innerWidth >= 780 && e.newState === "open";
    picker.style.inset = "";
    picker.style.removeProperty("--picker-top");
    if (!wide) return;
    var spot = beside(byId("choose-theme").getBoundingClientRect(), picker.offsetWidth, picker.offsetHeight);
    picker.style.setProperty("--picker-top", spot.top + "px");
    picker.style.inset = spot.top + "px auto auto " + spot.left + "px";
  });

  // ---- the sidebar steps aside, and stays aside where the host can remember it
  function rail(off, save) {
    if (off) document.body.dataset.rail = "off"; else delete document.body.dataset.rail;
    byId("show-rail").hidden = !off;
    if (!save || host.labels !== "server") return;
    fetch("/prefs", { method: "POST", headers: { "Content-Type": "application/json", "X-Attention-Token": host.token },
                      body: JSON.stringify({ rail: off ? "off" : "on" }) }).catch(function () {});
  }
  byId("hide-rail").addEventListener("click", function () { closeMenus(); rail(true, true); });
  byId("show-rail").addEventListener("click", function () { rail(false, true); });
  rail(host.rail === "off");
  tail();
  if (host.refreshing) { busy("Checking sources"); watch(); }
  else if (host.schedule === "open") writeRefresh("/opened", {}).then(function (result) {
    if (result.started) { busy("Checking sources"); watch(); }
  }).catch(failed);
})();
