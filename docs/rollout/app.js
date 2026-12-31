"use strict";

const get = id => document.getElementById(id);
function node(tag, text, style) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (style) el.className = style;
  return el;
}
function requireValid(condition) {
  if (!condition) throw new Error("Check the layout, queries and document IDs in your capture.");
}
const id = n => Number.isInteger(n) && n >= 0 && n < 2 ** 31;
function vector(xs, length) {
  requireValid(Array.isArray(xs) && xs.length === length);
}
function fields(obj, names) {
  requireValid(obj && typeof obj === "object" && !Array.isArray(obj) &&
    Object.keys(obj).sort().join(" ") === names && names.split(" ").every(k => Object.hasOwn(obj,k)));
}
function normalize(xs, limit) {
  requireValid(Array.isArray(xs) && xs.every(n => id(n) && n < limit) && new Set(xs).size === xs.length);
  xs.sort((a,b) => a-b);
}
function validate(data) {
  fields(data,"format layout observed queries shards states");
  const {format,layout,shards,queries,states,observed} = data;
  requireValid(format === "stratum.rollout.v1" && typeof layout === "string" && /^[A-Za-z0-9_.-]{1,64}$/.test(layout));
  requireValid(id(shards) && shards > 0 && shards <= 128);
  requireValid(Array.isArray(queries) && queries.length && queries.length <= 128 &&
    queries.every(id) && new Set(queries).size === queries.length);
  fields(observed,"layout results");
  requireValid(observed.layout === layout);
  function check(rows, partial) {
    vector(rows,queries.length);
    for (const xs of rows) {
      if (partial && xs === null) continue;
      vector(xs,5);
      normalize(xs,2 ** 31);
    }
  }
  check(observed.results,true);
  requireValid(Array.isArray(states) && states.length && states.length <= 4096);
  const seen = new Set();
  for (const s of states) {
    fields(s,"results stale");
    normalize(s.stale,shards);
    requireValid(!seen.has(s.stale.join()));
    seen.add(s.stale.join());
    check(s.results,false);
  }
  return data;
}
function compare(data) {
  const matches = data.states.filter(s => data.observed.results.every((xs,i) => !xs || xs.join() === s.results[i].join()));
  let index = -1, best = matches.length * (matches.length-1)/2;
  data.observed.results.forEach((xs,i) => {
    if (xs) return;
    const counts = new Map();
    let cost = 0;
    for (const state of matches) {
      const key = state.results[i].join(), count = counts.get(key) || 0;
      cost += count;
      counts.set(key,count+1);
    }
    if (cost < best) {
      index = i;
      best = cost;
    }
  });
  return {matches,index};
}

const next = get("next");
const omission = get("omit");
let mode, data, mask = 7, omit = null;

function renderGrid({matches,count},shards) {
  const grid = get("matrix");
  const common = get("common");
  const small = mode === "start";
  common.hidden = !small;
  if (small) {
    const label = node("span","Always stale"), extra = node("span","Possible extra shard");
    common.replaceChildren(label,node("b","0"),node("b","1"),extra);
    for (const shard of [2,4,5,13,"None"]) common.append(node("span",shard,"candidate"));
  }
  grid.classList.toggle("guided",small);
  grid.classList.toggle("compact",shards !== 16);
  grid.replaceChildren();
  const header = node("div",undefined,"row");
  header.setAttribute("aria-hidden","true");
  header.append(node("b","Shard IDs"));
  if (shards === 16) for (let i=0;i<16;i++) header.append(node("span",i));
  if (count) grid.append(header);
  for (const state of matches.slice(0,16)) {
    const row = node("div",undefined,"row");
    row.append(node("b",state.stale.join(", ") || "None"));
    if (shards === 16) for (let i=0;i<16;i++) {
      const stale = state.stale.includes(i);
      const cell = node("span",stale ? "×" : "·",stale ? "old" : "");
      cell.setAttribute("aria-hidden","true");
      row.append(cell);
    }
    grid.append(row);
  }
  get("hint").textContent = (count>16 ? "Showing the first 16 of "+count.toLocaleString("en-US")+". " : "")+
    (!count ? "No matching shard set to display." : count === 1 ? "Confirm the result against the worker versions." :
      "Each row shows one possible set of shards using the old ranking.");
}

function describe({count,index,incomplete,unverified},queries) {
  const finding = get("finding"), diff = get("diff"), detail = get("detail");
  finding.textContent = unverified ? "Layout unverified" : incomplete ? "One partial match" :
    count === 1 ? "One configuration fits" : !count ? "No configuration fits" :
    (count === 5 ? "Five" : count === 2 ? "Two" : count.toLocaleString("en-US"))+" explanations fit";
  diff.textContent = "";
  if (mode === "start") {
    detail.textContent = "Two queries gave identical results in five cases. Try a third to separate them.";
    next.textContent = "Test query 739";
  } else if (mode === "739") {
    detail.textContent = "Only shards 0, 1 and 2 fit if at most three shards are stale.";
    diff.append("Query 739 returned ",node("strong","1314 and 2530")," in place of 1194 and 4224. What if four shards are stale?");
    next.textContent = "Check all 65,536 cases";
  } else if (mode === "guard") {
    detail.textContent = "Shard 13 can also be stale. All three queries return the same IDs either way.";
    diff.textContent = "Query 203 can tell these two cases apart.";
    next.textContent = "Test query 203";
  } else if (mode === "203") {
    detail.textContent = "Shards 0, 1 and 2 fit. Query 203 rules out shard 13.";
    diff.append("The response included ",node("strong","2689 and 3696"),". With shard 13 it would include 845 and 1549 instead.");
    next.textContent = "Replay from start";
  } else if (mode === "full") {
    const coverage = references.full.coverage;
    detail.textContent = omit === null ? "All four responses agree on this layout. Change a shard or remove a response." :
      "One response is missing. Restore query "+omit+" to cross-check this case.";
    const unique = omit === null ? coverage.unique : coverage.without[omit];
    diff.textContent = (omit === null ? "All four queries" : "The three remaining queries")+
      " distinguish "+unique.toLocaleString("en-US")+" of 65,536 cases on this index.";
    next.textContent = omit === null ? "Remove query 15" : "Restore query "+omit;
  } else {
    detail.textContent = unverified ? "Check placement, snapshot, route, cache, tie order and ranker versions before comparing." :
      !count ? "Check the index snapshot and shard layout before inferring worker versions." :
      index >= 0 ? "Run query "+queries[index]+" on the same route. Add its five IDs to the file and reopen it." :
      count === 1 ? "Only one modeled configuration matches. Verify the actual worker versions before acting." :
      "These queries cannot separate the candidates. Check worker versions or capture a different query.";
  }
  diff.hidden = !diff.textContent;
}

function render() {
  const local = mode === "local", full = mode === "full";
  const release = data.format === FINGERPRINT;
  get("route").hidden = !release;
  const tracing = data.format === RANK_HISTORY;
  get("history-tab").setAttribute("aria-pressed",String(tracing));
  get("shard-review").hidden = release || tracing;
  get("history-view").hidden = !tracing;
  get("release").setAttribute("aria-pressed",String(release));
  document.querySelector("h1").textContent = release ? "Did the index or scorer change?" : "Which shards kept the old ranking?";
  const guide = tracing ? "history-guide" : release ? "release-guide" : "";
  for (const block of get("method").children) block.hidden = block.className !== guide;
  if (tracing) {
    renderHistory(data, local);
    return;
  }
  if (release) {
    renderRelease(data, local);
    return;
  }
  const {queries,shards} = data.plan || data;
  const observed = data.observed.results;
  let report;
  if (data.format === PLAN) report = inspectPlan(data);
  else {
    report = compare(data);
    report.count = report.matches.length;
    report.modeled = data.states.length;
  }
  get("source").textContent = local ? "Local capture · "+ (data.layout || data.plan.layout.route) : "Search rollout · SciFact simulation";
  get("reset").hidden = !local;
  get("link").hidden = local;
  get("modes").hidden = local;
  get("full").setAttribute("aria-pressed",String(full));
  get("guided").setAttribute("aria-pressed",String(!full));
  get("controls").hidden = !full;
  if (full) {
    omission.value = omit === null ? "" : String(omit);
    [...get("shards").children].forEach((button,i)=>button.setAttribute("aria-pressed",String(Boolean(mask & (1<<i)))));
  }
  get("message").textContent = "";
  next.hidden = local;
  describe(report,queries);
  get("total").textContent = observed.filter(Boolean).length+" of "+queries.length+
    " queries · "+report.modeled.toLocaleString("en-US")+" configurations";
  renderGrid(report,shards);
  get("ids").replaceChildren();
  observed.forEach((xs,i) => {
    const row = node("div",undefined,"result");
    row.append(node("strong","Query "+queries[i]),node("span",xs ? xs.join("  ") : "No response"));
    if (!local && (mode === "739" || mode === "203") && queries[i] === Number(mode)) row.classList.add("changed");
    get("ids").append(row);
  });
}

function publicLink() {
  const link = new URL(location.href);
  link.search = "";
  link.hash = "";
  if (mode === "history") return historyLink(link);
  if (mode === "full") {
    link.searchParams.set("plan","full");
    if (omit !== null) link.searchParams.set("omit",omit);
    if (mask !== 7) link.searchParams.set("state",mask);
  } else if (mode === "release") {
    link.searchParams.set("plan","release");
    if (get("depth").value !== "3") link.searchParams.set("depth",get("depth").value);
    if (get("deployed").value !== "3") link.searchParams.set("deployed",get("deployed").value);
    if (get("fault").value !== "stale") link.searchParams.set("fault",get("fault").value);
  } else if (mode !== "start" && mode !== "local") link.searchParams.set("probe",mode);
  return link;
}

function replay(step, user = true) {
  mode = step;
  if (mode === "history") data = validateHistory(searchHistories[get("project").value]);
  else if (mode === "release") data = releaseRun();
  else if (mode === "full") data = simulate(references.full.plan,mask,omit);
  else if (mode === "guard" || mode === "203") data = simulate(references.guard.plan,7,mode === "guard" ? 203 : null);
  else {
    data = validate(structuredClone(simulation));
    if (mode === "739") data.observed.results[2] = data.states.find(s=>s.stale.join()==="0,1,2").results[2];
  }
  get("error").hidden = true;
  render();
  if (user) {
    if (/^https?:$/.test(location.protocol)) history.replaceState(null,"",publicLink());
    const top = get("finding").getBoundingClientRect().top;
    if (top < 0 || top > innerHeight-125) get("finding").scrollIntoView({block:"center"});
  }
}
for (const q of references.full.plan.queries) omission.add(new Option(String(q),String(q)));
for (let i=0;i<16;i++) {
  const b = node("button",String(i));
  b.type = "button";
  b.setAttribute("aria-label","Shard "+i+" stale");
  b.onclick = () => {mask ^= 1<<i;replay("full");};
  get("shards").append(b);
}
omission.onchange = () => {omit = omission.value ? Number(omission.value) : null; replay("full");};
get("history-tab").onclick = get("project").onchange = () => replay("history");
get("guided").onclick = () => replay("start");
get("full").onclick = () => replay("full");
get("release").onclick = () => replay("release");
for (const id of ["depth","deployed","fault"]) get(id).onchange = () => replay("release");
next.onclick = () => {
  if (data.format === RANK_HISTORY) return toggleEdit();
  if (mode === "release") {
    get("fault").value = get("fault").value === "clean" ? "build" : "clean";
    replay("release");
    return;
  }
  if (mode === "full") {
    omit = omit === null ? 15 : null;
    replay("full");
  } else replay({start:"739","739":"guard",guard:"203","203":"start"}[mode]);
};
get("reset").onclick = () => {
  const tracing = data.format === RANK_HISTORY;
  replay(tracing ? "history" : "start");
  get(tracing ? "history-tab" : "guided").focus();
};
get("link").onclick = async () => {
  if (mode === "local") return;
  const link = publicLink();
  try {
    await navigator.clipboard.writeText(link.href);
    get("message").textContent = "Example link copied";
  } catch { get("message").textContent = link.href; }
};
get("save").onclick = () => {
  const a = node("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(data)],{type:"application/json"}));
  a.download = "capture.json";
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
const file = get("file");
get("open").onclick = () => file.click();
file.onchange = async () => {
  const item = file.files[0];
  if (!item) return;
  file.value = "";
  get("open").disabled = true;
  try {
    requireValid(item.size <= 1048576);
    const raw = new TextDecoder("utf-8",{fatal:true}).decode(await item.arrayBuffer());
    const input = JSON.parse(raw);
    const parsed = input?.format === RANK_HISTORY ? validateHistory(input) : input?.format === FINGERPRINT ? validateRelease(input) : input?.format === PLAN ? validatePlan(input) : validate(input);
    const keys = s => (s.match(/"(?:[^"\\]|\\.)*"\s*:/g) || []).length;
    requireValid(keys(raw) === keys(JSON.stringify(parsed)));
    data = parsed;
    mode = "local";
    get("error").hidden = true;
    render();
    get("finding").focus();
  } catch {
    get("error").textContent = "Couldn’t load this capture. Check the layout, IDs and 1 MiB limit. The previous review is unchanged.";
    get("error").hidden = false;
  } finally { get("open").disabled = false; }
};
const params = new URLSearchParams(location.search);
if (params.get("plan") === "history") {
  if (["toolz","paired"].includes(params.get("example"))) get("project").value = params.get("example");
  replay("history",false);
  openHistoryLink(params);
} else if (params.get("plan") === "release") {
  for (const id of ["depth","deployed","fault"]) {
    const select = get(id);
    if ([...select.options].some(item => item.value === params.get(id))) select.value=params.get(id);
  }
  replay("release",false);
} else if (params.get("plan") === "full") {
  const input = params.get("state");
  if (/^\d{1,5}$/.test(input) && Number(input) < 65536) mask = Number(input);
  const q = Number(params.get("omit"));
  if (references.full.plan.queries.includes(q)) omit = q;
  replay("full",false);
} else replay(["739","guard","203"].includes(params.get("probe")) ? params.get("probe") : "start",false);
