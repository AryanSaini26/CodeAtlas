"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const el = (tag, content) => {
    const node = document.createElement(tag);
    if (content !== undefined) node.textContent = content;
    return node;
  };
  const methods = {
    diverse: ["Call diversity", "Cover new API symbols first, then new packages and call sites. Break ties with the shorter check."],
    fastest: ["Fastest first", "Take the quickest remaining check, including startup for any new release."],
    coverage: ["Symbol coverage", "Cover as many new API symbols as possible. Break ties by estimated time."],
    keyword: ["Name match", "Prioritize test names that share words with the changed symbols."],
    priority: ["List order", "Follow the handpicked release list, oldest versions first within each package. This order benefits from the choice of examples."]
  };
  const params = new URLSearchParams(location.search);
  const records = window.stratumReplays;
  if (!records) return;
  let order = Object.hasOwn(methods, params.get("order")) ? params.get("order") : "diverse";
  const family = $("family");
  const budget = $("budget");
  if (Object.hasOwn(records, params.get("family"))) family.value = params.get("family");
  const start = Number(params.get("ms"));
  if (start >= 100 && start <= 5000) budget.value = String(start);
  const label = packageName => ({starlette:"Starlette", openai:"OpenAI", typer:"Typer"})[packageName];
  const short = ms => ms > 999 ? (ms/1000).toFixed(2) + " s" : ms + " ms";
  const buttons = {};
  for (const [key, method] of Object.entries(methods)) {
    const button = el("button");
    button.type = "button";
    button.className = "strategy";
    button.append(el("b", method[0]));
    const meter = el("span");
    meter.className = "meter";
    meter.append(el("i"), el("em"));
    button.append(meter, el("span"));
    button.addEventListener("click", () => {order = key; update();});
    $("strategies").append(button);
    buttons[key] = button;
  }
  function describe(row) {
    if (row.verdict === "baseline-fail")
      return "Strict mode already failed on an app deprecation warning. The new TypeError doesn’t count as an extra regression.";
    if (row.verdict === "unchanged") return "The check passed three times on each version.";
    if (row.package === "starlette") return "The test client passed app= to HTTPX. The constructor rejected that argument after the update.";
    if (row.package === "openai") return "The SDK forwarded proxies= to HTTPX. The updated constructor rejected that keyword.";
    return "A missing required argument no longer produced the expected usage error. The supplied argument still worked.";
  }
  function detail(row, cost, end, limit) {
    const item = el("details");
    const head = el("summary");
    const info = el("span");
    info.className = "row";
    const prior = row.baseline !== "pass";
    const late = end > limit;
    const status = el("strong", prior ? "Prior failure" : row.candidate === "pass" ? "Passed" : !cost || late ? "Missed" : "Caught");
    if (prior) status.className = "prior";
    else if (row.candidate !== "pass") status.className = "bad";
    info.append(el("span", label(row.package) + " " + row.version), el("span", row.name), el("span", cost ? "At " + short(end) : prior ? "Baseline" : "Over budget"), status);
    head.append(info);
    item.append(head, el("p", describe(row)));
    const timing = cost ? "The queue adds " + cost + " ms for this check. " : "";
    item.append(el("p",timing + "Baseline median startup took " + row.startup_ms + " ms. The check took " + row.test_ms + " ms." + (late ? " It finished after the deadline." : "")));
    const p = el("p");
    if (row.calls.length) {
      const call = row.calls[0];
      const src = row.package === "starlette" ? "Kludex/starlette/blob/" + row.version + "/starlette/testclient.py" : "openai/openai-python/blob/v" + row.version + "/src/openai/_base_client.py";
      const anchor = el("a", call.caller + ":" + call.line);
      anchor.href = "https://github.com/" + src + "#L" + call.line;
      p.append("Observed before the update at ", anchor, " → ", el("code",call.symbol));
    } else {
      p.append("No direct call crossed the module boundary. The order falls back to timing when no other signal is available.");
    }
    item.append(p);
    return item;
  }
  function update() {
    const ms = Number(budget.value);
    const record = records[family.value];
    const step = Object.keys(record.steps).filter(k => Number(k) <= ms).pop();
    const choices = record.steps[step];
    const selected = choices[order];
    const {queue, found, known, estimate} = selected;
    const excluded = new Set(Object.keys(record.checks));
    const limit = (ms/1000).toFixed(1) + " s";
    $("time").textContent = limit;
    budget.setAttribute("aria-valuetext", limit);
    $("expand").textContent = ms < 5000 ? "Try full budget" : "Try a tighter budget";
    for (const [key, button] of Object.entries(buttons)) {
      const row = choices[key];
      button.setAttribute("aria-pressed", String(key === order));
      button.querySelector("em").textContent = row.found + " / " + row.known;
      button.querySelector("i").style.setProperty("--reach", (100*row.found/row.known) + "%");
      button.lastChild.textContent = row.first ? short(row.first) : "None";
      button.setAttribute("aria-label", methods[key][0] + ", " + row.found + " of " + row.known + " caught. First alert " + button.lastChild.textContent);
    }
    $("finding").textContent = found + " of " + known + (known === 1 ? " failure caught" : " failures caught");
    $("diagnosis").textContent = !queue.length ? "No approved check fits yet. Increase the budget to include the first startup." :
      family.value === "httpx" ? "HTTPX removed app= and proxies=. One Starlette and two OpenAI checks failed. A strict warning already failed before the update." :
      "Typer 0.17.4 missed a required argument after Click changed. Direct call tracing saw no matching boundary, so the selected tests matter.";
    $("queue").textContent = methods[order][0];
    $("methodLabel").textContent = methods[order][1];
    $("count").textContent = queue.length + " of " + excluded.size + " checks selected";
    $("duration").textContent = estimate + " of " + ms + " ms planned";
    $("used").style.width = (100*estimate/ms) + "%";
    $("picked").replaceChildren();
    $("excluded").replaceChildren();
    for (const [key, cost, end] of queue) {
      $("picked").append(detail(record.checks[key], cost, end, ms));
      excluded.delete(key);
    }
    if (!queue.length) $("picked").append(el("p", "No checks selected at this budget."));
    for (const key of excluded) $("excluded").append(detail(record.checks[key], null, null, ms));
    if (!excluded.size) $("excluded").append(el("p", "All recorded checks fit."));
    $("spoken").textContent = methods[order][0] + ". " + $("finding").textContent + " within " + limit;
    $("qualifier").textContent = "Expand any check for its baseline timings and observed call. The replay includes outcomes for checks left out of the plan.";
    const dir = "benchmarks/downstream/" + family.value + "/";
    $("command").textContent = "stratum downstream " + dir + "policy.json " + dir + "base.json --candidate " + dir + "candidate.json --budget-ms " + ms + " --strategy " + order;
    if (location.protocol !== "file:") history.replaceState(null, "", "?family=" + family.value + "&ms=" + ms + "&order=" + order + location.hash);
  }
  $("expand").addEventListener("click", () => { budget.value = Number(budget.value) === 5000 ? "1000" : "5000"; update(); });
  family.addEventListener("change", update);
  budget.addEventListener("input", update);
  update();
  $("loading").hidden = true;
  $("workspace").hidden = false;
})();
