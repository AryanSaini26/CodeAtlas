"use strict";

const byId = id => document.getElementById(id);
const methods = [
  ["anchors", "Insertion strategy"],
  ["widest", "Widest module coverage"],
];

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function verdict(outcome) {
  if (!outcome.failed) return ["stable", "Suite passed"];
  return outcome.hits.anchors ? ["found", "Detected"] : ["missed", "Missed"];
}

function present(records) {
  let [name, mode, line] = location.hash.slice(1).split("/");
  if (!records.some(p => p.name === name)) name = "jmespath";
  if (mode !== "guarded") mode = "early";
  byId("project").value = name;
  const toggles = document.querySelectorAll("[data-mode]");

  function inspect(project, row, save) {
    const outcome = row[mode];
    for (const button of byId("sites").children) {
      button.setAttribute("aria-pressed", button.textContent === String(row.line));
    }
    if (save) history.replaceState(null, "", "#" + [name, mode, row.line].join("/"));
    byId("verdict").textContent = verdict(outcome)[1] + " / Insertion strategy";
    byId("function").textContent = row.function + "()";
    const link = byId("source");
    link.href = "https://github.com/" + project.project + "/blob/" + project.base +
      "/" + project.source + "#L" + row.line;
    link.textContent = project.source + " · " + row.line;
    byId("outcome").textContent = outcome.failed + " of " + project.count +
      " tests failed on both runs of the reference subset.";
    const choices = byId("choices-made");
    choices.replaceChildren();
    for (const [key, label] of methods) {
      const selected = row.selectors[key][0];
      const caption = element("p", label);
      const result = element("strong", !selected ? "No pick" : outcome.hits[key] ? "Failed" : "Passed");
      if (outcome.failed && !outcome.hits[key]) result.className = "miss";
      if (!outcome.failed) result.className = "neutral";
      caption.append(result);
      choices.append(caption, element("code", selected || "No eligible test"));
    }
  }

  function draw(initial = false) {
    const project = records.find(p => p.name === name);
    const rows = project.cases;
    const failing = rows.filter(r => r[mode].failed);
    for (const toggle of toggles) {
      toggle.setAttribute("aria-pressed", toggle.dataset.mode === mode);
    }
    byId("scope").textContent = rows.length + " edits / " + project.count + " tests each";
    byId("operator").textContent = mode === "early" ? "Return None early" : "Add an input guard";
    byId("effect").textContent = mode === "early"
      ? "Insert a return just before the original. Every input reaching it gets None."
      : "Return None only when the first data argument is falsy. Reaching the line may be harmless.";
    const bars = byId("bars");
    bars.replaceChildren();
    for (const [key, label] of methods) {
      const hits = failing.filter(r => r[mode].hits[key]).length;
      const bar = element("div", label);
      bar.className = "bar";
      bar.append(element("strong", hits + " / " + failing.length));
      const track = document.createElement("div");
      track.className = "track";
      const fill = document.createElement("div");
      fill.style.width = (failing.length ? 100 * hits / failing.length : 0) + "%";
      track.append(fill);
      bars.append(bar, track);
    }
    const stable = rows.length - failing.length;
    byId("denominator").textContent = "Scores count detections across " + failing.length +
      " edits that caused failures." + (stable ? " The other " + stable +
        (stable === 1 ? " edit passed." : " edits passed.") : "");
    const sites = byId("sites");
    sites.replaceChildren();
    for (const row of rows) {
      const button = element("button", row.line);
      const [state, label] = verdict(row[mode]);
      button.className = state;
      button.title = row.function + ", line " + row.line + " · " + label;
      button.setAttribute("aria-label", button.title);
      button.addEventListener("click", () => inspect(project, row, true));
      sites.append(button);
    }
    const first = (initial && rows.find(r => String(r.line) === line)) ||
      failing.find(r => !r[mode].hits.anchors) || failing[0] || rows[0];
    inspect(project, first, !initial);
  }

  byId("project").addEventListener("change", event => {
    name = event.target.value;
    draw();
  });
  for (const toggle of toggles) {
    toggle.addEventListener("click", () => {
      if (mode === toggle.dataset.mode) return;
      mode = toggle.dataset.mode;
      draw();
    });
  }
  draw(true);
  byId("lab").hidden = false;
}

fetch("insertions.json")
  .then(response => {
    if (!response.ok) throw new Error("Missing replay");
    return response.json();
  })
  .then(present)
  .catch(() => {
    byId("status").textContent = "Replay unavailable. Reload the page or see Method for the recorded data.";
  });
