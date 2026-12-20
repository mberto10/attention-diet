  // ---- usage: what the run's lists read, kept and cost. Read from the host each time the view opens.
  byId("show-usage").hidden = !host.usage;
  function money(usd) {
    if (usd == null) return "–";
    if (usd >= 1) return "$" + usd.toFixed(2);
    var ct = usd * 100;
    return (ct >= 10 ? ct.toFixed(0) : ct >= 0.1 || !ct ? ct.toFixed(1) : ct.toFixed(2)) + " ct";
  }
  function plural(n, word) { return n.toLocaleString("en-GB") + " " + word + (n === 1 ? "" : "s"); }
  function usage() {
    var sub = byId("usage-sub"), bars = byId("usage-bars");
    fetch("/usage").then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (u) {
      sub.textContent = "";
      add(sub, el("b", "", u.charged_usd >= 1 || !u.charged_usd ? "$" + u.charged_usd.toFixed(2) : money(u.charged_usd)),
          document.createTextNode(" spent · " + plural(u.runs, "run") +
            (u.refreshes ? " · " + u.refreshes + (u.refreshes === 1 ? " refresh" : " refreshes") : "") + " · " + u.days + " days"));
      sub.title = u.budget_usd != null ? "Up to $" + u.budget_usd.toFixed(2) + " per run" : "";
      var most = Math.max.apply(null, u.lists.map(function (row) { return row.judged; }).concat(1));
      var costed = u.lists.some(function (row) { return row.charged_usd != null; });
      bars.textContent = "";
      bars.classList.toggle("nocost", !costed);
      add(bars, el("div", "caps"), el("div", "caps", "Kept of read"), el("div", "caps r"), el("div", "caps r cost", "Cost"));
      u.lists.forEach(function (row) {  // every bar on one scale: the longest is the list that read the most
        var state = !row.runs ? "not read in this time" : row.status === "checked" ? "" :
          row.status === "partial" ? "partly read" : row.status === "skipped" ? "skipped" : "last read failed";
        var name = add(el("div", "name", row.name), el("small", state ? "bad" : "", state || sourceName(row)));
        name.title = row.name + " · " + sourceName(row) + (row.calls ? " · " + plural(row.calls, "call") : "");
        var bar = el("div", "bar"), read = el("i"), kept = el("i", "kept");
        read.style.width = 100 * row.judged / most + "%";
        kept.style.width = 100 * row.kept / most + "%";
        if (!row.kept) kept.hidden = true;
        add(bar, read, kept);
        var num = add(el("div", "num"), document.createTextNode(row.kept.toLocaleString("en-GB") + " "),
                      el("small", "", "/ " + row.judged.toLocaleString("en-GB")));
        var cost = el("div", "cost", row.charged_usd == null ? "" : money(row.charged_usd));
        if (row.charged_usd != null && row.kept) cost.title = money(row.charged_usd / row.kept) + " per kept story";
        add(bars, name, bar, num, cost);
      });
      var since = u.cost_since ? new Date(u.cost_since * 1000) : null, start = Date.now() - u.days * 86400000;
      var count = function (n, what) { return n.toLocaleString("en-GB") + (n === 1 ? " item " : " items ") + what; };
      var health = [u.fallback ? "A second model answered " + count(u.fallback, "the first left open.") : "",
                    u.unanswered ? "No model answered " + count(u.unanswered, "that the next run asks about again.") : "",
                    (u.quiet || []).length ? "Read every time and never an item: " + u.quiet.join(", ") + "." : "",
                    (u.unavailable || []).length ? "Never readable in this time: " + u.unavailable.join(", ") + "." : ""];
      var costs = !u.lists.length ? "No stream was read in this time." :
        !since ? "Cost per stream appears after the next run. The total covers every run." :
        since.getTime() > start + 86400000 ? "Cost per stream counts since " +
          since.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) + ". The total covers every run." : "";
      byId("usage-foot").textContent = health.concat(costs).filter(Boolean).join(" ");
    }).catch(function () { sub.textContent = "Couldn’t load usage. Open the view again to retry."; });
  }

