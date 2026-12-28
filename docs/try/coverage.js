"use strict";
const get = id => document.getElementById(id);
const titles = {
  empty: "Toolz · Empty sequences",
  annotations: "Toolz · Function annotations",
  length: "Toolz · Invalid lengths",
  cache: "JMESPath · Parser cache",
  comparison: "JMESPath · Boolean comparison",
  wrapping: "wcwidth · Mandatory breaks",
};
const states = {both:"Both runs", full_only:"Broader run only", missed:"Never reached"};
const kinds = {statements:"Statements", branches:"Branch exits"};
function element(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}

function display(data) {
  const menu = get("patch");
  for (const row of data) {
    const option = element("option", titles[row.name]);
    option.value = row.name;
    menu.append(option);
  }
  const [name, kind] = location.hash.slice(1).split("/");
  menu.value = data.some(r => r.name === name) ? name : "annotations";
  let view = kind === "branches" ? kind : "statements";
  const tabs = document.querySelectorAll("[data-view]");

  function draw(save) {
    const row = data.find(r => r.name === menu.value);
    const url = "https://github.com/" + row.project;
    const file = row.files[0];
    if (save) history.replaceState(null, "", "#" + row.name + "/" + view);
    get("commit").href = url + "/commit/" + row.head;
    get("revision").textContent = row.head.slice(0, 8) + " / Python 3.12";
    const missed = row.counts.statements.missed;
    get("headline").textContent = missed ? missed + " statements never ran" :
      row.counts.branches.missed ? "One or more exits missed" : "No measured gaps";
    const chart = get("meters");
    chart.replaceChildren();
    for (const [key, label] of Object.entries(kinds)) {
      const counts = row.counts[key];
      const total = Object.keys(states).reduce((sum,state) => sum + counts[state], 0);
      const heading = element("div",label);
      heading.className = "chart-heading";
      heading.append(element("strong",total ? (total-counts.missed) + " / " + total : "None"));
      chart.append(heading);
      if (!total) continue;
      const meter = document.createElement("div");
      meter.className = "meter";
      meter.setAttribute("role","img");
      meter.setAttribute("aria-label",Object.entries(states).map(([state,title]) => title + " " + counts[state]).join(", "));
      for (const state of Object.keys(states)) {
        const segment = document.createElement("span");
        segment.className = state;
        segment.style.width = 100 * counts[state] / total + "%";
        segment.title = counts[state] + " · " + states[state];
        meter.append(segment);
      }
      chart.append(meter);
    }
    const extra = row.counts.statements.full_only;
    const exits = row.counts.branches.full_only;
    get("summary").textContent = extra || exits ?
      "The broader run reached " + extra + " more statements and " + exits + " more branch " + (exits === 1 ? "exit." : "exits.") :
      "The broader run reached the same changed statements and branch exits.";
    for (const tab of tabs) tab.setAttribute("aria-pressed",tab.dataset.view === view);
    get("path").textContent = file.path;
    const grid = get("points");
    grid.className = view === "branches" ? "wide" : "";
    grid.replaceChildren();
    const points = Object.keys(states).flatMap(state => file[view][state].map(point => {
      const [line, dest] = Array.isArray(point) ? point : [point,0];
      return {line,dest,state};
    }));
    points.sort((a,b) => a.line-b.line || a.dest-b.dest);
    for (const {line,dest,state} of points) {
      const label = String(line) + (dest ? " → " + (dest<0 ? "exit" : dest) : "");
      const link = element("a",label);
      link.href = url + "/blob/" + row.head + "/" + file.path + "#L" + line;
      link.className = state;
      link.title = states[state] + " · " + label;
      link.setAttribute("aria-label",link.title);
      grid.append(link);
    }
    get("hint").textContent = points.length ? "Open a location to inspect the committed source." : "No changed line starts a measured branch.";
    get("small").textContent = "First run / " + row.passed.early + " passed";
    get("test").textContent = row.early;
    get("large").textContent = "Broader subset / " + row.passed.full + " passed";
    get("suite").replaceChildren(...row.reference.map(path => element("code", path)));
  }
  for (const tab of tabs) tab.addEventListener("click", () => {view = tab.dataset.view;draw(true);});
  menu.addEventListener("change", () => draw(true));
  draw(false);
  get("lab").hidden = false;
}
fetch("patches.json").then(r => {
  if (!r.ok) throw new Error("missing data");
  return r.json();
}).then(display).catch(() => {
  get("status").textContent = "Could not load the evidence. See Method for the raw measurements.";
});
