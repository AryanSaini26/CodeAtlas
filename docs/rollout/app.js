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

let local = false;
let data;
const next = get("next");
function render() {
  const {matches,index} = compare(data);
  const count = matches.length, observed = data.observed.results;
  const measured = observed.filter(Boolean).length;
  get("source").textContent = local ? "Local file · "+data.layout : "Search rollout · SciFact simulation";
  get("reset").hidden = !local;
  get("link").hidden = local;
  get("message").textContent = "";
  get("finding").textContent = count === 1 ? "One configuration fits" : !count ? "No configuration fits" :
    (count === 5 ? "Five" : count.toLocaleString())+" explanations fit";
  get("detail").textContent = !count ? "Check the index snapshot and shard layout. Don’t infer a version from these results." :
    count === 1 ? "Only one modeled configuration matches. Verify the actual worker versions before acting." :
    index === -1 ? "These queries cannot separate the candidates. Check worker versions or capture a different query." :
    local ? "Run query "+data.queries[index]+" on the same route. Add its five IDs to the file and reopen it." :
    "Two queries returned the same five documents across these configurations. A third can tell them apart.";
  next.hidden = local;
  next.textContent = index === -1 ? "Replay from start" : "Test query "+data.queries[index];
  get("total").textContent = measured+" queries tested · "+data.states.length.toLocaleString()+" configurations";
  const grid = get("matrix");
  grid.classList.toggle("compact",data.shards !== 16);
  grid.replaceChildren();
  const header = node("div",undefined,"row");
  header.setAttribute("aria-hidden","true");
  header.append(node("b","Shard IDs"));
  if (data.shards === 16) for (let i=0;i<16;i++) header.append(node("span",i));
  grid.append(header);
  for (const state of matches.slice(0,16)) {
    const row = node("div",undefined,"row");
    row.append(node("b",state.stale.join(", ") || "None"));
    if (data.shards === 16) for (let i=0;i<16;i++) {
      const stale = state.stale.includes(i);
      const cell = node("span",stale ? "×" : "·",stale ? "old" : "");
      cell.setAttribute("aria-hidden","true");
      row.append(cell);
    }
    grid.append(row);
  }
  get("hint").textContent = (count>16 ? "Showing the first 16 of "+count+". " : "")+
    (!count ? "No matching shard set." : count === 1 ? "The listed shards may still use the old ranking." :
      "Each row shows one possible set of shards using the old ranking.");
  get("ids").replaceChildren();
  observed.forEach((xs,i) => {
    if (!xs) return;
    const row = node("div",undefined,"result");
    row.append(node("strong","Query "+data.queries[i]),node("span",xs.join("  ")));
    get("ids").append(row);
  });
  if (!measured) get("ids").append(node("p","No observations yet."));
  get("diff").hidden = local || !observed[2];
  get("diff").textContent = "If only shards 0 and 1 were stale, query 739 would include 1194 and 4224 instead of 1314 and 2530.";
}
function replay(reveal) {
  data = validate(structuredClone(simulation));
  if (reveal) data.observed.results[2] = data.states.find(s=>s.stale.join()==="0,1,2").results[2];
  local = false;
  get("error").hidden = true;
  render();
}
next.onclick = () => replay(!data.observed.results[2]);
get("reset").onclick = () => replay(false);
get("link").onclick = async () => {
  if (local) return;
  const link = new URL(location.pathname,location.origin);
  if (data.observed.results[2]) link.searchParams.set("probe","739");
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
    const parsed = validate(JSON.parse(raw));
    requireValid((raw.match(/"(?:[^"\\]|\\.)*"\s*:/g) || []).length === 8+2*parsed.states.length);
    data = parsed;
    local = true;
    get("error").hidden = true;
    render();
  } catch {
    get("error").textContent = "Couldn’t load this capture. Check the layout, IDs and 1 MiB limit. The previous review is unchanged.";
    get("error").hidden = false;
  } finally { get("open").disabled = false; }
};
replay(new URLSearchParams(location.search).get("probe") === "739");
