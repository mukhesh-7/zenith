"""The operator console page.

One self-contained document: no CDN, no build step, no framework. That is not
minimalism for its own sake — the page has to render on a host that is inside a
private network, has no egress, and is having a bad day. A console that needs to fetch
a script from the internet to tell you the network is broken is a console that does not
work when it is needed.

It is a *view*. Every fact on it comes from the same endpoints an operator could curl
by hand, and it has no way to change anything.

Held as a constant rather than read from a file: reading at import time is a side
effect at import time, and reading per request is filesystem I/O on a page whose whole
job is to work when things are failing.
"""

from __future__ import annotations

from typing import Final

_TEMPLATE: Final = """\
<!doctype html>
<html lang="en" data-base="__BASE__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Zenith — operator console</title>
<style>
  :root {
    --bg: #fbfbfa; --panel: #ffffff; --ink: #1a1c1e; --muted: #6b7280;
    --line: #e5e7eb; --ok: #15803d; --warn: #b45309; --fail: #b91c1c;
    --ok-bg: #dcfce7; --warn-bg: #fef3c7; --fail-bg: #fee2e2; --accent: #1d4ed8;
    --mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #0e1013; --panel: #16191d; --ink: #e6e8ea; --muted: #9aa1ab;
      --line: #262b31; --ok: #4ade80; --warn: #fbbf24; --fail: #f87171;
      --ok-bg: #0d2c19; --warn-bg: #2e2308; --fail-bg: #2d1113; --accent: #7ea2ff;
    }
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: var(--bg); color: var(--ink);
    font: 15px/1.55 ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  }
  .wrap { max-width: 1000px; margin: 0 auto; padding: 28px 20px 64px; }
  header { display: flex; flex-wrap: wrap; gap: 12px; align-items: baseline;
           justify-content: space-between; margin-bottom: 4px; }
  h1 { font-size: 20px; margin: 0; letter-spacing: -0.01em; }
  h1 span { color: var(--muted); font-weight: 400; }
  h2 { font-size: 12px; text-transform: uppercase; letter-spacing: .09em;
       color: var(--muted); margin: 28px 0 10px; font-weight: 600; }
  .controls { display: flex; gap: 8px; align-items: center; }
  button {
    font: inherit; font-size: 13px; padding: 5px 12px; border-radius: 7px;
    border: 1px solid var(--line); background: var(--panel); color: var(--ink);
    cursor: pointer;
  }
  button:hover { border-color: var(--accent); color: var(--accent); }
  .panel { background: var(--panel); border: 1px solid var(--line);
           border-radius: 11px; overflow: hidden; }
  .pad { padding: 14px 16px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); }
  .cell { padding: 12px 16px; border-right: 1px solid var(--line);
          border-bottom: 1px solid var(--line); }
  .k { font-size: 11px; text-transform: uppercase; letter-spacing: .07em;
       color: var(--muted); margin-bottom: 3px; }
  .v { font-family: var(--mono); font-size: 14px; word-break: break-word; }
  table { width: 100%; border-collapse: collapse; }
  th { text-align: left; font-size: 11px; text-transform: uppercase;
       letter-spacing: .07em; color: var(--muted); font-weight: 600;
       padding: 10px 16px; border-bottom: 1px solid var(--line); }
  td { padding: 11px 16px; border-bottom: 1px solid var(--line);
       font-family: var(--mono); font-size: 13.5px; }
  tr:last-child td { border-bottom: 0; }
  .pill { display: inline-block; padding: 2px 9px; border-radius: 999px;
          font-size: 11.5px; font-weight: 600; font-family: var(--mono); }
  .pill.ok { background: var(--ok-bg); color: var(--ok); }
  .pill.degraded { background: var(--warn-bg); color: var(--warn); }
  .pill.failed { background: var(--fail-bg); color: var(--fail); }
  .pill.unknown { background: var(--line); color: var(--muted); }
  .spark { display: inline-flex; align-items: flex-end; gap: 2px; height: 18px; }
  .spark i { width: 4px; background: var(--accent); opacity: .45; border-radius: 1px; }
  .spark i.bad { background: var(--fail); opacity: .8; }
  .muted { color: var(--muted); }
  .note { border-left: 3px solid var(--accent); background: var(--panel);
          border-radius: 0 9px 9px 0; padding: 12px 16px; margin: 22px 0 0;
          font-size: 13.5px; }
  .note b { font-weight: 600; }
  code { font-family: var(--mono); font-size: 12.5px; background: var(--bg);
         border: 1px solid var(--line); border-radius: 5px; padding: 1px 5px; }
  footer { margin-top: 30px; font-size: 12.5px; color: var(--muted); }
  .dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%;
         background: var(--muted); margin-right: 6px; vertical-align: middle; }
  .dot.live { background: var(--ok); }
  .dot.stale { background: var(--fail); }
</style>
</head>
<body>
<div class="wrap">

  <header>
    <h1>Zenith <span id="role">…</span></h1>
    <div class="controls">
      <span class="muted" style="font-size:12.5px">
        <span class="dot" id="dot"></span><span id="tick">connecting…</span>
      </span>
      <button id="pause">Pause</button>
      <button id="now">Refresh</button>
    </div>
  </header>

  <h2>Process</h2>
  <div class="panel"><div class="grid" id="process"></div></div>

  <h2>Dependencies</h2>
  <div class="panel">
    <table>
      <thead><tr>
        <th>Status</th><th>Dependency</th><th>Latency</th>
        <th>Recent</th><th>Required</th><th>Detail</th>
      </tr></thead>
      <tbody id="deps">
        <tr><td colspan="6" class="muted">loading…</td></tr>
      </tbody>
    </table>
  </div>

  <h2>Configuration</h2>
  <div class="panel" id="config"><div class="pad muted">loading…</div></div>

  <div class="note">
    <b>Phase 2 — Infrastructure.</b> What runs is the platform underneath the product:
    health, configuration, migrations, leader election, graceful shutdown. There are no
    connectors, no schema, and no models, benchmarks, or reports endpoints — each is
    listed against the phase that owns it in <code>docs/phases/</code>. This console is
    read-only; it cannot change anything it displays.
  </div>

  <footer>
    Same facts as <code>/health/dependencies</code>, <code>/ops/info</code>, and
    <code>zenith admin diagnose</code>. Correlation id of the last poll:
    <span id="cid" class="v">—</span>
  </footer>
</div>

<script>
(function () {
  "use strict";
  var BASE = document.documentElement.getAttribute("data-base") || "";
  var HISTORY = 20;
  var history = {};
  var timer = null, paused = false, interval = 5000;

  function el(id) { return document.getElementById(id); }
  function text(value) { return value === null || value === undefined ? "—" : String(value); }

  function esc(value) {
    return text(value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function get(path) {
    return fetch(BASE + path, { headers: { "Accept": "application/json" } })
      .then(function (response) {
        var cid = response.headers.get("X-Correlation-ID");
        if (cid) { el("cid").textContent = cid; }
        if (!response.ok && response.status !== 503) { throw new Error(response.status); }
        return response.json();
      });
  }

  function duration(seconds) {
    if (seconds === null || seconds === undefined) { return "—"; }
    var total = Math.floor(seconds);
    if (total < 60) { return seconds.toFixed(1) + "s"; }
    var m = Math.floor(total / 60), s = total % 60;
    if (m < 60) { return m + "m " + s + "s"; }
    var h = Math.floor(m / 60); m = m % 60;
    if (h < 24) { return h + "h " + m + "m"; }
    return Math.floor(h / 24) + "d " + (h % 24) + "h";
  }

  function pill(status) {
    var known = ["ok", "degraded", "failed"].indexOf(status) >= 0 ? status : "unknown";
    return '<span class="pill ' + known + '">' + esc(status || "unknown") + "</span>";
  }

  function spark(name) {
    var series = history[name] || [];
    if (!series.length) { return '<span class="muted">—</span>'; }
    var peak = Math.max.apply(null, series.map(function (p) { return p.ms || 0; })) || 1;
    return '<span class="spark">' + series.map(function (p) {
      var height = Math.max(2, Math.round(((p.ms || 0) / peak) * 18));
      return '<i class="' + (p.ok ? "" : "bad") + '" style="height:' + height + 'px"></i>';
    }).join("") + "</span>";
  }

  function record(dependencies) {
    dependencies.forEach(function (dep) {
      var series = history[dep.name] || (history[dep.name] = []);
      series.push({ ms: dep.latency_ms, ok: dep.status === "ok" });
      if (series.length > HISTORY) { series.shift(); }
    });
  }

  function renderProcess(info) {
    el("role").textContent = info.role + " · " + info.env;
    document.title = "Zenith " + info.role + " — " + info.env;
    var fields = [
      ["version", info.version], ["role", info.role], ["environment", info.env],
      ["instance", info.instance], ["uptime", duration(info.uptime_s)],
      ["python", info.python], ["pid", info.pid],
      ["accepting traffic", info.accepting_traffic ? "yes" : "no"]
    ];
    el("process").innerHTML = fields.map(function (f) {
      return '<div class="cell"><div class="k">' + esc(f[0]) +
             '</div><div class="v">' + esc(f[1]) + "</div></div>";
    }).join("");
  }

  function renderDeps(report) {
    var deps = report.dependencies || [];
    record(deps);
    if (!deps.length) {
      el("deps").innerHTML = '<tr><td colspan="6" class="muted">' +
        "no dependencies wired for this role</td></tr>";
      return;
    }
    el("deps").innerHTML = deps.map(function (dep) {
      return "<tr>" +
        "<td>" + pill(dep.status) + "</td>" +
        "<td>" + esc(dep.name) + "</td>" +
        "<td>" + (dep.latency_ms === null ? "—" : dep.latency_ms.toFixed(1) + "ms") + "</td>" +
        "<td>" + spark(dep.name) + "</td>" +
        "<td>" + (dep.required ? "yes" : "no") + "</td>" +
        '<td class="muted">' + esc(dep.detail || "") + "</td>" +
        "</tr>";
    }).join("");
  }

  function renderConfig(payload) {
    if (!payload || !payload.available) {
      el("config").innerHTML = '<div class="pad muted">' +
        "Hidden outside debug mode. Read it with <code>zenith admin config</code>, " +
        "which needs shell access rather than a URL.</div>";
      return;
    }
    var settings = payload.settings || [];
    if (!settings.length) {
      el("config").innerHTML = '<div class="pad muted">every setting is at its default</div>';
      return;
    }
    el("config").innerHTML = "<table><thead><tr><th>Variable</th><th>Value</th>" +
      "<th>Origin</th></tr></thead><tbody>" + settings.map(function (s) {
        return "<tr><td>" + esc(s.variable) + "</td><td>" + esc(s.value) +
               '</td><td class="muted">' + esc(s.origin) + "</td></tr>";
      }).join("") + "</tbody></table>";
  }

  function poll() {
    return Promise.all([
      get("/ops/info").then(renderProcess),
      get("/health/dependencies").then(renderDeps),
      get("/ops/config").then(renderConfig)
    ]).then(function () {
      el("dot").className = "dot live";
      el("tick").textContent = "updated " + new Date().toLocaleTimeString();
    }).catch(function (error) {
      el("dot").className = "dot stale";
      el("tick").textContent = "unreachable (" + error.message + ")";
    });
  }

  function schedule() {
    if (timer) { clearInterval(timer); }
    if (!paused) { timer = setInterval(poll, interval); }
  }

  el("pause").addEventListener("click", function () {
    paused = !paused;
    this.textContent = paused ? "Resume" : "Pause";
    if (paused && timer) { clearInterval(timer); timer = null; }
    else { schedule(); }
  });
  el("now").addEventListener("click", poll);

  // Polling a process that nobody is looking at wastes probe budget on the very
  // dependencies the page exists to protect.
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) { if (timer) { clearInterval(timer); timer = null; } }
    else if (!paused) { poll(); schedule(); }
  });

  poll();
  schedule();
})();
</script>
</body>
</html>
"""


def render_console(base_path: str = "") -> str:
    """Render the page for a given mount point.

    The base path is substituted server-side rather than guessed in the browser: behind
    a proxy that mounts the API under a prefix, a page that builds its own URLs from
    `location.pathname` polls the wrong host the moment anyone adds a trailing slash.
    """
    return _TEMPLATE.replace("__BASE__", base_path.rstrip("/"))
