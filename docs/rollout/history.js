"use strict";

const RANK_HISTORY = "stratum.rank-history.v1";
const skips = {
  "file-limit": "This commit changed more than 16 package files. File trials were skipped.",
  "no-single-file": "Edit trials need exactly one restoring file present in both versions.",
  "size-limit": "The file exceeds 4,000 lines or 256 KiB. Edit trials were skipped.",
  "edit-limit": "The file has more than 64 edits. Edit trials were skipped."
};

// Recorded in a temporary Git repository. The regression test reconstructs this trace.
searchHistories.paired = {"format":"stratum.rank-history.v1","commits":["aa7669d3bbfd08b84a5366682b4283f5a4d31c46","2823b81a39e099cb25062f017efed2d86db88592"],"focus":"metric","leaders":["pkg/main.py","pkg/other.py"],"replay":{"changed":3,"files":[{"path":"pkg/main.py","top":"pkg/other.py"},{"path":"pkg/new.py","top":"pkg/other.py"},{"path":"pkg/other.py","top":"pkg/other.py"}],"edits":[],"skip":"no-single-file","pairs":[{"left":0,"right":1,"top":"pkg/other.py"},{"left":0,"right":2,"top":"pkg/main.py"},{"left":1,"right":2,"top":"pkg/other.py"}]},"traces":[{"name":"metric","path":"pkg/main.py","states":"+-"}]};

function validateHistory(report) {
  fields(report,"commits focus format leaders replay traces");
  const {format,commits,focus,traces,leaders,replay} = report;
  const path = value => typeof value === "string" && /^[^\u0000-\u001f\u007f]{1,240}$/u.test(value);
  const hit = value => value === null || path(value);
  requireValid(format === RANK_HISTORY && Array.isArray(commits) && commits.length >= 2 && commits.length <= 65);
  requireValid(commits.every(v => typeof v === "string" && /^[a-f0-9]{40}([a-f0-9]{24})?$/.test(v)) &&
    new Set(commits).size === commits.length);
  requireValid(Array.isArray(traces) && traces.length > 0 && traces.length <= 512);
  for (const row of traces) {
    fields(row,"name path states");
    requireValid(typeof row.name === "string" && /^[a-zA-Z]\w{4,63}$/.test(row.name) && path(row.path));
    requireValid(typeof row.states === "string" && /^\+[+?-]+$/.test(row.states) && row.states.length === commits.length);
  }
  requireValid(new Set(traces.map(t=>t.name)).size === traces.length);
  const target = traces.find(t=>t.name === focus);
  vector(leaders,commits.length);
  requireValid(target && leaders.every((v,i)=>hit(v) && target.states[i] ===
    (v === null ? "?" : v === target.path ? "+" : "-")));
  requireValid((replay !== null) === target.states.includes("+-"));
  if (!replay) return report;
  const hasPairs = Object.hasOwn(replay,"pairs");
  fields(replay,hasPairs ? "changed edits files pairs skip" : "changed edits files skip");
  const {changed,files,edits,skip} = replay;
  requireValid(id(changed) && changed > 0 && changed <= 16384 &&
    (skip === null || typeof skip === "string" && Object.hasOwn(skips,skip)));
  requireValid((skip === "file-limit") === (changed > 16));
  vector(files,changed > 16 ? 0 : changed);
  for (const file of files) {
    fields(file,"path top");
    requireValid(path(file.path) && hit(file.top));
  }
  requireValid(new Set(files.map(f=>f.path)).size === files.length);
  requireValid(Array.isArray(edits) && edits.length <= 64 && (skip === null) === (edits.length > 0));
  if (edits.length) requireValid(files.filter(f=>f.top === target.path).length === 1);
  if (hasPairs) {
    requireValid(skip === "no-single-file" && changed >= 2 && changed <= 8 &&
      files.every(f=>f.top !== target.path));
    vector(replay.pairs,changed*(changed-1)/2);
    let k = 0;
    for (let i=0;i<changed;i++) for (let j=i+1;j<changed;j++) {
      const pair = replay.pairs[k++];
      fields(pair,"left right top");
      requireValid(pair.left === i && pair.right === j && hit(pair.top));
    }
  }
  let end = 1, oldEnd = 1;
  for (const op of edits) {
    fields(op,"count mentions oldCount oldStart start top");
    requireValid(hit(op.top) && typeof op.mentions === "boolean");
    requireValid([op.start,op.count,op.oldStart,op.oldCount].every(id) && op.count + op.oldCount > 0);
    requireValid(op.start >= end && op.oldStart >= oldEnd && op.start-end === op.oldStart-oldEnd);
    end = op.start + op.count;
    oldEnd = op.oldStart + op.oldCount;
    requireValid(end <= 4001 && oldEnd <= 4001);
  }
  return report;
}

function historyLink(url) {
  url.searchParams.set("plan","history");
  if (get("project").value !== "humanize") url.searchParams.set("example",get("project").value);
  const edit = get("edits").querySelector('[aria-pressed="true"]');
  if (edit) url.searchParams.set("edit",edit.value);
  const cursor = get("cursor");
  if (cursor.value !== cursor.defaultValue) url.searchParams.set("at",cursor.value);
  return url;
}

function openHistoryLink(params) {
  const cursor = get("cursor");
  const position = params.get("at");
  if (/^\d{1,2}$/.test(position) && Number(position) > 0 && Number(position) <= Number(cursor.max)) {
    cursor.value = position;
    cursor.oninput();
  }
  const edit = params.get("edit");
  if (/^\d{1,2}$/.test(edit)) get("edits").children[Number(edit)-1]?.click();
}

function updateHistoryLink() {
  if (mode === "history" && /^https?:$/.test(location.protocol)) history.replaceState(null,"",publicLink());
}

function drawTrack(d, row, start, local) {
  const ticks = get("ticks"), cursor = get("cursor");
  ticks.replaceChildren(...Array.from(row.states, state => node("span",undefined,
    state === "+" ? "first" : state === "-" ? "below" : "gap")));
  cursor.max = String(d.commits.length);
  cursor.value = cursor.defaultValue = String(start+1);
  cursor.oninput = () => {
    const i = Number(cursor.value)-1, sha = d.commits[i];
    for (const [j,tick] of [...ticks.children].entries()) tick.classList.toggle("current",i===j);
    const ref = node(local ? "samp" : "a",sha.slice(0,8));
    if (!local) {
      const repo = get("project").value === "toolz" ? "pytoolz/toolz" : "python-humanize/humanize";
      ref.href = "https://github.com/"+repo+"/commit/"+sha;
    }
    const text = "Commit "+(i+1)+" of "+d.commits.length;
    const winner = d.leaders[i];
    const result = winner ? "First result "+winner : "Tracking gap";
    cursor.setAttribute("aria-valuetext",text+", "+result);
    const position = get("position");
    position.replaceChildren(node("span",text),ref);
    if (winner) position.append(node("span","First result"),node("samp",winner));
    else position.append(node("span","Tracking gap"));
  };
  cursor.oninput();
  cursor.onchange = updateHistoryLink;
}

function lines(op) {
  if (!op.count) return "deletion after line "+(op.start-1);
  return op.count === 1 ? "line "+op.start : "lines "+op.start+"–"+(op.start+op.count-1);
}

function toggleEdit() {
  const list = get("edits");
  (list.querySelector('[aria-pressed="true"]') || list.querySelector(".preferred"))?.click();
}

function drawTrials(d, row, start) {
  const {skip,files,edits} = d.replay;
  const original = d.leaders[start], target = row.path;
  const restored = files.filter(f=>f.top===target);
  const working = edits.filter(e=>e.top===target);
  const preferred = working[0] || edits[0];
  const list = get("edits");
  get("commit-title").textContent = "First result at "+d.commits[start].slice(0,8);
  get("trial-title").textContent = edits.length ? "Restore one edit" : "File replay";
  get("file-note").textContent = skip ? skips[skip] : restored[0].path;
  get("file-details").hidden = !files.length;
  get("file-details").open = !edits.length;
  get("file-title").textContent = "File trials · "+restored.length+" of "+files.length+" restored first place";
  get("files").replaceChildren(...files.map(f=>{
    const line = node("div",undefined,"trial");
    line.append(node("samp",f.path),node("span",f.top === target ? "Restored" : f.top ? "Still below" : "Gap"));
    return line;
  }));
  if (d.replay.pairs) {
    const pairs = d.replay.pairs;
    const wins = pairs.filter(p=>p.top===target);
    get("trial-title").textContent = "Two-file replay";
    get("file-note").textContent = "No single file restored first place. "+
      wins.length+" of "+pairs.length+" pairs restored it when replayed together.";
    get("files").append(node("strong","File pairs"));
    for (const pair of pairs) {
      const line = node("div",undefined,"trial");
      line.append(node("samp",files[pair.left].path+" + "+files[pair.right].path),
        node("span",pair.top === target ? "Restored" : pair.top ? "Still below" : "Gap"));
      get("files").append(line);
    }
  } else if (!restored.length && files.length > 8) {
    get("file-note").textContent = "No single file restored first place. Pair replay is limited to eight changed files.";
  }
  const ranking = get("ranking");
  function show(selected) {
    const op = edits[selected];
    const top = op ? op.top : original;
    const outcome = !op ? "Original result" : top === target ? "First place restored" : top ? "Still below first" : "Tracking gap";
    ranking.replaceChildren(node("strong",outcome),node("samp",top || "No comparison"));
    ranking.classList.toggle("restored",top === target);
    if (op) {
      ranking.append(node("p","Restored "+lines(op)+". "+
        (op.mentions ? "The edit includes “"+d.focus+"”." : "Neither side of this edit contains “"+d.focus+"”.")));
    } else ranking.append(node("p","The declaration is in "+target+"."));
    for (const [i,b] of [...list.children].entries()) b.setAttribute("aria-pressed",String(i===selected));
    next.hidden = !preferred;
    if (!preferred) return;
    next.textContent = op ? "Show original" : "Try "+lines(preferred);
    const note = get("diff");
    note.hidden = false;
    if (op) note.textContent = outcome+" · "+(top || "No comparable file")+
      (op.mentions ? "" : ". The edit never mentions “"+d.focus+"”.");
    else note.textContent = working.length+" of "+edits.length+" individual edits restored first place in the replay.";
  }
  list.replaceChildren(...edits.map((op,i)=>{
    const b = node("button",undefined,op === preferred ? "preferred" : "");
    b.type = "button";
    b.value = String(i+1);
    const label = lines(op);
    b.append(node("span",label[0].toUpperCase()+label.slice(1)),node("span","−"+op.oldCount+"  +"+op.count));
    b.onclick = () => {
      show(b.getAttribute("aria-pressed") === "true" ? -1 : i);
      updateHistoryLink();
    };
    return b;
  }));
  show(-1);
}

function renderHistory(d, local) {
  for (const key of ["modes","link","project-label"]) get(key).hidden = local;
  get("reset").hidden = !local;
  for (const key of ["guided","full"]) get(key).setAttribute("aria-pressed","false");
  get("source").textContent = local ? "Local rank history" : "Search · "+get("project").value+" · SQLite FTS5";
  document.querySelector("h1").textContent = "Which edit changed the first result?";
  get("message").textContent = "";
  const row = d.traces.find(r=>r.name === d.focus);
  const start = d.replay ? row.states.indexOf("+-")+1 : 0;
  next.hidden = get("diff").hidden = true;
  get("diff").textContent = "";
  get("replays").hidden = !d.replay;
  get("edits").replaceChildren();
  if (d.replay) {
    const duration = row.states.slice(start).match(/^-+/)[0].length;
    get("finding").textContent = "“"+d.focus+"” lost first place for "+duration+(duration===1 ? " commit" : " commits");
    const recovered = row.states.endsWith("+") && !row.states.includes("?");
    get("detail").textContent = "The declaration stayed in "+row.path+". "+
      (recovered ? "Checking only the first and last commits would miss the drop." : "Inspect its first loss below.");
    drawTrials(d,row,start);
  } else {
    get("finding").textContent = "No confirmed drop for “"+d.focus+"”";
    get("detail").textContent = row.states.includes("?") ?
      "Tracking gaps interrupt the comparison. Check moves, deletions and duplicate names." :
      "The declaration in "+row.path+" ranked first throughout the selected range.";
  }
  const example = !local && get("project").value === "paired";
  if (example) {
    get("source").textContent = "Synthetic Git history · SQLite FTS5";
    get("detail").textContent = "The definition grew longer and a competing file repeated the query. Compare the individual restores with the pairs below.";
  }
  drawTrack(d,row,start,local || example);
  const lost = d.traces.filter(r=>r.states.includes("+-")).length;
  const gaps = d.traces.filter(r=>r.states.includes("?")).length;
  get("names-title").textContent = d.traces.length+(d.traces.length===1?" name":" names")+" tracked · "+lost+" lost first place · "+gaps+" with gaps";
  get("names-title").parentElement.open = false;
  get("names").replaceChildren(...d.traces.map(r=>{
    const line = node("div",undefined,"trial");
    line.append(node("samp",r.name),node("span",r.states.includes("+-") ? "Dropped" : "No confirmed drop"),
      node("span",r.states.includes("?") ? "Gaps" : "Continuous"));
    return line;
  }));
}
