"use strict";
const cases = [
  {
    slug: "django", project: "Django", repo: "django/django", pr: 13297,
    title: "A URL slug breaks a SQLite query",
    symptom: "After an upgrade, a TemplateView passes a slug to a database filter. SQLite rejects the value. An ordinary string works.",
    paths: ["django/db/backends/sqlite3/operations.py", "django/views/generic/base.py"],
    changed: "django/views/generic/base.py",
    why: "The slug reached SQLite as a lazy wrapper. The fix changed how the view passed URL arguments into its context, upstream of the database error."
  },
  {
    slug: "matplotlib", project: "Matplotlib", repo: "matplotlib/matplotlib", pr: 20859,
    title: "A legend fails on a subfigure",
    symptom: "Calling legend() on a Figure works. Calling the same method on a SubFigure fails when the legend checks its parent.",
    paths: ["lib/matplotlib/legend.py", "lib/matplotlib/figure.py"],
    changed: "lib/matplotlib/legend.py",
    why: "Here the last local path was the better lead. The legend checked for a Figure. The patch made it accept the shared FigureBase class, which also covers SubFigure."
  },
  {
    slug: "xarray", project: "xarray", repo: "pydata/xarray", pr: 3677,
    title: "Two ways to merge, two outcomes",
    symptom: "xr.merge([ds, da]) combines a Dataset and a DataArray. Calling ds.merge(da) on the same objects fails.",
    paths: ["xarray/core/common.py", "xarray/core/merge.py"],
    changed: "xarray/core/dataset.py",
    why: "Both first choices missed. The Dataset method needed to convert the DataArray before merging. Stratum ranked the changed file second."
  }
];
const el = id => document.getElementById(id);
const labels = ["Last local path", "Stratum’s first lead", "Neither file"];
const answers = new Map();
// Totals and scorable denominators are checked against the frozen packet replay.
const outcomes = {
  "all": [680, 370, 550, 530, 224],
  "split": [42, 21, 37, 33, 12],
  "missing": [512, 241, 394, 394, 139]
};
function compare() {
  const [total, first, five, scored, lines] = outcomes[el("subset").value];
  const rows = [
    ["First file matched", first, total],
    ["A file in the first five matched", five, total],
    ["A changed line was visible", lines, scored]
  ];
  el("counts").replaceChildren(...rows.map(([name, value, max]) => {
    const row = document.createElement("div");
    const label = document.createElement("span");
    const bar = document.createElement("meter");
    const count = document.createElement("strong");
    label.textContent = name;
    bar.setAttribute("aria-hidden", "true");
    bar.max = max;
    bar.value = value;
    count.textContent = value + " / " + max;
    row.append(label, bar, count);
    return row;
  }));
}
el("subset").addEventListener("change", compare);
compare();
let active;
function reveal(i, selected, focus) {
  const item = cases[i];
  const match = selected === 2 ? !item.paths.includes(item.changed) : item.paths[selected] === item.changed;
  answers.set(i, selected);
  el("choices").hidden = true;
  el("verdict").textContent = (match ? "Matched" : "Missed") + " · You chose " + labels[selected].toLowerCase();
  el("file").textContent = item.changed;
  el("reason").textContent = item.why;
  el("diff").href = "https://github.com/" + item.repo + "/pull/" + item.pr + "/files";
  const next = cases.findIndex((_, j) => j > i && !answers.has(j));
  const j = next < 0 ? cases.findIndex((_, k) => !answers.has(k)) : next;
  el("next").href = j < 0 ? "#local" : "#" + cases[j].slug;
  el("next").textContent = j < 0 ? "Try your own →" : "Next case →";
  el("result").hidden = false;
  if (focus) el("file").focus({preventScroll: true});
}
function render(i, focus) {
  active = i;
  const item = cases[i];
  el("cases").replaceChildren(...cases.map((c, j) => {
    const a = document.createElement("a");
    a.href = "#" + c.slug;
    a.textContent = c.project;
    if (i === j) a.setAttribute("aria-current", "step");
    return a;
  }));
  el("number").textContent = "0" + (i + 1) + " / 03  ·  " + item.project + " #" + item.pr;
  el("title").textContent = item.title;
  el("symptom").textContent = item.symptom;
  el("result").hidden = true;
  el("choices").hidden = false;
  el("choices").replaceChildren(...labels.map((label, j) => {
    const button = document.createElement("button");
    const name = document.createElement("span");
    name.textContent = label;
    button.append(name);
    if (j < 2) {
      const path = document.createElement("code");
      item.paths[j].split("/").forEach((part, k) => {
        if (k) path.append("/", document.createElement("wbr"));
        path.append(part);
      });
      button.append(path);
    }
    button.addEventListener("click", () => reveal(i, j, true));
    return button;
  }));
  if (answers.has(i)) reveal(i, answers.get(i), false);
  if (focus) el("title").focus({preventScroll: true});
}
function route(initial) {
  const index = cases.findIndex(c => "#" + c.slug === location.hash);
  if (index === -1 && active !== undefined && location.hash) return;
  render(Math.max(0, index), !initial);
  if (!initial) el("game").scrollIntoView({block:"nearest"});
}
el("game").hidden = false;
route(true);
window.addEventListener("hashchange", () => route(false));
document.querySelectorAll("[data-copy]").forEach(button => {
  button.addEventListener("click", async () => {
    const field = el(button.dataset.copy);
    try {
      await navigator.clipboard.writeText(field.textContent);
      button.textContent = "Copied";
      el("status").textContent = "Command copied.";
      setTimeout(() => {button.textContent = "Copy";}, 2000);
    } catch {
      const range = document.createRange();
      range.selectNodeContents(field);
      window.getSelection().removeAllRanges();
      window.getSelection().addRange(range);
      el("status").textContent = "Command selected. Use your device’s Copy action.";
    }
  });
});
