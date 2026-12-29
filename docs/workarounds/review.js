"use strict";
(() => {
  const get = id => document.getElementById(id);
  const reports = window.workerReports;
  const labels = ["Working", "Broken", "Proposed"];
  const scenario = get("scenario");
  const path = get("path");
  const descriptions = {
    recorded: "Measured on Linux with a synthetic consumer. The example tests use a shared scratch directory.",
    missing: "Simulation. The pip candidate capture is withheld to show what a missing CI job looks like.",
    locked: "Simulation. The pip candidate uses the captured broken pair, as if an old lock had survived.",
    unrelated: "Simulation. The same version cap protects a different behavior. The test results are unchanged.",
    local: "Local report. This tab displays the supplied CLI results without uploading or authenticating them."
  };
  let trial = 0;
  let imported;
  let activeReport;
  const element = (name, content, style) => {
    const el = document.createElement(name);
    if (content !== undefined) el.textContent = content;
    if (style) el.className = style;
    return el;
  };
  const svg = (name, attrs, content) => {
    const el = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
    if (content !== undefined) el.textContent = content;
    return el;
  };
  const selectReport = () => scenario.value === "local" ? imported : reports[scenario.value];
  const string = value => typeof value === "string" && value.length <= 512;
  const list = value => Array.isArray(value) && value.length <= 256 && value.every(string);
  const pair = value => value && string(value.pytest) && string(value.xdist);
  const titleFor = item => {
    const interpreter = "Python " + item.python;
    return (item.path === "uv-linux" || item.path === "pip-linux")
      ? item.path.split("-")[0] + " · " + interpreter
      : item.path + " · " + interpreter;
  };

  // This is a viewer for CLI reports. Re-run the CLI over original captures
  // for any decision. Neither file contents nor names are treated as markup.
  function validate(report) {
    const ok = report && report.schema === "stratum.workaround-report.v1" &&
      ["pytest<9.2", "pytest<9.2.0"].includes(report.restriction) &&
      ["loadgroup", "other", "unknown"].includes(report.reason) &&
      string(report.run) && string(report.revision) && string(report.source) &&
      Array.isArray(report.paths) && report.paths.length > 0 && report.paths.length <= 32 &&
      new Set(report.paths.map(row => row.path)).size === report.paths.length &&
      report.paths.every(row => string(row.path) && string(row.python) && string(row.system) &&
        list(row.tests) && row.tests.length > 0 && list(row.issues) &&
        Array.isArray(row.stages) && row.stages.length === 3 &&
        row.stages.every((stage, i) =>
          stage.stage === ["working", "broken", "candidate"][i] &&
          pair(stage.requested) && list(stage.issues) &&
          Array.isArray(stage.probes) && stage.probes.length <= 3 &&
          Array.isArray(stage.suite) && stage.suite.length <= 2 &&
          [...stage.probes, ...stage.suite].every(run =>
            ["passed", "split", "together", "incomplete"].includes(run.state) &&
            list(run.issues) && Array.isArray(run.workers) && run.workers.length <= 256 &&
            run.workers.every(w => w === null || string(w)) &&
            (run.pytest === null || string(run.pytest)) && (run.xdist === null || string(run.xdist)) &&
            Number.isInteger(run.passed) && run.passed >= 0 && run.passed <= 1024
          )
        ) &&
        row.ready === (!row.issues.length && row.stages.every(s => !s.issues.length)) &&
        (!row.ready || (report.reason === "loadgroup" && row.stages.every((stage, i) =>
          stage.probes.length === 3 && stage.suite.length === (i === 1 ? 0 : 2) &&
          [...stage.probes, ...stage.suite].every(t => !t.issues.length &&
            t.pytest === stage.requested.pytest && t.xdist === stage.requested.xdist &&
            t.workers.every(w => w === "gw0" || w === "gw1")) &&
          stage.probes.every(t => t.passed === 8 && t.workers.length === 8 &&
            new Set(t.workers).size === 2 && new Set(t.workers.slice(0, 4)).size === (i === 1 ? 2 : 1) &&
            t.state === (i === 1 ? "split" : "together")) &&
          stage.suite.every(t => t.passed === row.tests.length && t.state === "passed")
        )))
      ) &&
      report.ready === report.paths.every(row => row.ready);
    if (!ok) throw new Error("Unsupported report");
  }

  function mapWorkers(probe) {
    const plot = element("div", undefined, "map");
    if (!probe || probe.workers.length !== 8 ||
        !probe.workers.slice(0, 4).every(w => w === "gw0" || w === "gw1")) {
      plot.append(element("p", "Assignment unavailable", "blank"));
      return plot;
    }
    const workers = probe.workers.slice(0, 4);
    const graphic = svg("svg", {
      viewBox: "0 0 316 78", role: "img", class: probe.state,
      "aria-label": workers.map((w, i) => "Test " + (i + 1) + " on " + w).join(", ")
    });
    const points = workers.map((w, i) => [60 + i * 76, w === "gw0" ? 20 : 58]);
    for (const [name, y] of [["gw0", 20], ["gw1", 58]]) {
      graphic.append(svg("text", {x: 0, y: y + 5, class: "lane"}, name));
      graphic.append(svg("line", {x1: 38, x2: 310, y1: y, y2: y}));
    }
    graphic.append(svg("polyline", {points: points.map(p => p.join(",")).join(" ")}));
    points.forEach(([x, y], i) => {
      graphic.append(svg("circle", {cx: x, cy: y, r: 13.5}));
      graphic.append(svg("text", {x, y: y + 5}, i + 1));
    });
    plot.append(graphic);
    return plot;
  }

  const installed = probe => probe && pair(probe) ? probe.pytest + " / " + probe.xdist : "Unknown";
  function drawTrial() {
    const selected = activeReport.paths[Number(path.value)];
    const traces = get("traces");
    traces.replaceChildren();
    const states = [], probes = [];
    selected.stages.forEach((stage, i) => {
      const probe = stage.probes[trial];
      if (probe) probes.push(probe);
      const state = probe ? probe.state : "missing";
      const label = {together: "Together", split: "Split", incomplete: "Check", missing: "Missing"}[state] || "Check";
      states.push(label);
      const row = element("div", undefined, "trace");
      row.dataset.stage = stage.stage;
      const left = element("div");
      left.append(element("h3", labels[i]), element("span", installed(probe), "pair"));
      row.append(left, mapWorkers(probe), element("strong", label, "result " + state));
      traces.append(row);
    });
    const good = probes.filter(r => r.state === "split" || r.state === "together").length;
    get("hint").textContent = "Run " + (trial + 1) + " · pytest / xdist · " + (good === 3
      ? "Both workers were active in all three environments."
      : good + " of 3 environments have complete worker evidence.");
    get("status").textContent = get("verdict").textContent + ". " + titleFor(selected) +
      ", run " + (trial + 1) + ". " + labels.map((l, i) => l + " " + states[i]).join(". ");
    document.querySelectorAll("[data-trial]").forEach(button => {
      button.setAttribute("aria-pressed", String(Number(button.dataset.trial) === trial));
    });
  }

  function showPaths() {
    const target = get("paths");
    target.replaceChildren();
    activeReport.paths.forEach(item => {
      const details = element("details");
      const summary = element("summary");
      const line = element("span", undefined, "path-summary");
      line.append(element("span", titleFor(item) + " · " + item.system),
        element("span", item.ready ? "Ready for review" : "Hold", item.ready ? "ok" : "hold"));
      summary.append(line);
      details.append(summary);
      details.open = !item.ready;
      item.issues.forEach(text => details.append(element("p", text, "hold")));
      item.stages.forEach((stage, i) => {
        const expected = installed(stage.requested);
        const observed = new Set([...stage.probes, ...stage.suite].map(installed));
        const results = stage.probes.map(r => r.state).join(", ") || "no runs";
        const count = stage.suite.filter(r => r.state === "passed").length;
        const line = element("p");
        line.append(element("strong", labels[i] + " · "), element("code", expected));
        if (!observed.size || observed.size !== 1 || !observed.has(expected)) {
          line.append(" requested, " + ([...observed].join(", ") || "no versions") + " observed");
        }
        line.append(" · " + results + (i === 1 ? "" : " · consumer passed " + count + " of 2 runs"));
        details.append(line);
        if (stage.suite.length && stage.suite.every(t => t.state === "passed")) {
          const runs = stage.suite.map(t => t.workers.join(", ")).join(" · ");
          details.append(element("p", "Consumer workers in test order · " + runs));
        }
        stage.issues.forEach(text => details.append(element("p", text, "hold")));
      });
      const tests = element("p", "Selected tests · ");
      tests.append(element("code", item.tests.join(", ")));
      details.append(tests);
      target.append(details);
    });
  }

  function render() {
    const key = scenario.value;
    get("error").hidden = true;
    activeReport = selectReport();
    const problem = activeReport.paths.findIndex(item => !item.ready);
    path.replaceChildren(...activeReport.paths.map((item, index) => new Option(titleFor(item), String(index))));
    path.selectedIndex = Math.max(0, problem);
    trial = 0;
    const total = activeReport.paths.length;
    const ready = activeReport.paths.filter(p => p.ready).length;
    const summaries = {
      recorded: "With pytest 9.2 and xdist 3.8, the group split on all six runs. With xdist 3.9, it stayed together every time.",
      missing: "The pip install has no candidate run. A passing uv check can’t tell us what pip would install.",
      locked: "The pip job still has xdist 3.8.0. The group splits, and the proposed pair never ran.",
      unrelated: "This cap protects a different behavior. Worker assignments can’t tell us whether it’s safe to change.",
      local: ready + " of " + total + " install paths ready for review. Check each path below before changing your project."
    };
    get("verdict").textContent = activeReport.ready ? "Ready for review" : "Keep the cap";
    get("cap").textContent = activeReport.restriction;
    get("summary").textContent = summaries[key];
    get("switch").textContent = key === "recorded" ? "Try a missing run" : "Restore example";
    get("provenance").textContent = descriptions[key];
    get("download").hidden = key !== "recorded";
    get("scope").textContent = ready + " of " + total + " ready · " + activeReport.source +
      " · " + activeReport.run + " · " + activeReport.revision.slice(0, 8);
    get("action").textContent = activeReport.ready
      ? "Review the tested pair together. Check all constraints and run full CI before changing the cap."
      : "Keep the restriction until each required path has evidence for the documented cause.";
    drawTrial();
    showPaths();
  }

  if (!reports) return;
  Object.values(reports).forEach(validate);
  scenario.addEventListener("change", render);
  path.addEventListener("change", drawTrial);
  get("repeats").addEventListener("click", event => {
    if (event.target.dataset.trial === undefined) return;
    trial = Number(event.target.dataset.trial);
    drawTrial();
  });
  get("switch").addEventListener("click", () => {
    scenario.value = scenario.value === "recorded" ? "missing" : "recorded";
    render();
  });
  get("download").addEventListener("click", () => {
    const link = element("a");
    const blob = new Blob([JSON.stringify(reports.recorded, null, 2)], {type: "application/json"});
    link.href = URL.createObjectURL(blob);
    link.download = "stratum-working-example.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
  });
  get("open").addEventListener("click", () => get("file").click());
  get("file").addEventListener("change", async event => {
    const file = event.target.files[0];
    if (!file) return;
    get("open").disabled = true;
    get("error").hidden = true;
    try {
      if (file.size > 2 * 1024 * 1024) throw new Error("Too large");
      const data = JSON.parse(await file.text());
      validate(data);
      imported = data;
      if (!scenario.querySelector('[value="local"]')) scenario.add(new Option("Local report", "local"));
      scenario.value = "local";
      render();
      scenario.focus();
    } catch {
      get("error").textContent = "Can’t open this file. Choose a Stratum workarounds JSON report under 2 MiB. Your previous view is unchanged.";
      get("error").hidden = false;
    } finally {
      get("open").disabled = false;
      event.target.value = "";
    }
  });
  scenario.value = "recorded";
  render();
  get("loading").hidden = true;
  get("workspace").hidden = get("open").hidden = false;
})();
