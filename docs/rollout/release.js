"use strict";

const FINGERPRINT = "stratum.fingerprint.v1";
const profiles = ["Original","New scorer","New index","New index and scorer"];
function equalHits(a,b) {
  return a !== null && a.length === b.length && a.every((v,i) => v === b[i]);
}

function validateRelease(d) {
  fields(d,"build commits depth errors format observed queries ranks");
  const names = (list,max) => Array.isArray(list) && list.length <= max && new Set(list).size === list.length &&
    list.every(v => typeof v === "string" && /^[ -~]{1,240}$/.test(v) && v.trim());
  const commit = v => typeof v === "string" && /^[0-9a-f]{40}(?:[0-9a-f]{24})?$/.test(v);
  requireValid(d.format === FINGERPRINT && id(d.depth) && d.depth > 0 && d.depth <= 5 && [0,1].includes(d.errors));
  requireValid(names(d.commits,2) && d.commits.length === 2 && d.commits.every(commit));
  requireValid(names(d.queries,18) && d.queries.length);
  if (d.build !== null) {
    fields(d.build,"commit scorer");
    requireValid(commit(d.build.commit) && ["plain","weighted"].includes(d.build.scorer));
  }
  vector(d.observed,d.queries.length);
  vector(d.ranks,d.queries.length);
  d.ranks.forEach((row,i) => {
    vector(row,4);
    requireValid(row.every(v => names(v,d.depth)) && (d.observed[i] === null || names(d.observed[i],d.depth)));
  });
  for (let a=0;a<4;a++) for (let b=0;b<a;b++) {
    requireValid(d.ranks.filter(row => !equalHits(row[a],row[b])).length > 2*d.errors);
  }
  return d;
}

// Public demo responses come from the two frozen revisions. A stale reply is a
// single substitution. The intermediate build matched the candidate at all three depths.
function releaseRun() {
  const fixture = searchReleases[get("depth").value];
  const d = structuredClone(fixture.example);
  const fault = get("fault").value, other = fault === "build";
  if (other) get("deployed").value = "3";
  get("deployed").disabled = other;
  const c = Number(get("deployed").value);
  d.observed = d.ranks.map(row => row[c]);
  d.build = other ? fixture.unplanned : {commit:d.commits[c>>1],scorer:c%2 ? "weighted" : "plain"};
  if (fault === "stale") {
    const i = d.ranks.findIndex(row => row.some(x => !equalHits(x,row[c])));
    d.observed[i] = d.ranks[i].find(x => !equalHits(x,d.ranks[i][c]));
  } else if (fault === "missing") d.observed[0] = null;
  return d;
}

function inspectRelease(d) {
  const missing = d.observed.includes(null);
  const wrong = profiles.map((_,c) => d.observed.filter((x,i) => x && !equalHits(x,d.ranks[i][c])).length);
  const possible = wrong.map((_,i)=>i).filter(i => wrong[i]<=d.errors);
  const revision = d.build && d.commits.indexOf(d.build.commit);
  const reported = revision === null || revision < 0 ? revision : revision*2 + Number(d.build.scorer==="weighted");
  const found = possible.length===1 ? possible[0] : null;
  const ready = found !== null && found === reported && !missing && !wrong[found];
  return {wrong,possible,reported,found,missing,ready};
}

function renderRelease(d, local) {
  const {wrong,possible,reported,found,missing,ready} = inspectRelease(d);
  const issue = found !== null && wrong[found] > 0;
  let disagreement = "";
  if (issue) {
    const i = d.observed.findIndex((actual,j) => actual !== null && !equalHits(actual,d.ranks[j][found]));
    const actual = d.observed[i], expected = d.ranks[i][found];
    const k = Array.from({length:d.depth},(_,rank)=>rank).find(rank=>actual[rank]!==expected[rank]);
    const short = path => !path ? "no result" : local ? path : path.split("/").pop();
    disagreement = d.queries[i]+" · rank "+(k+1)+" returned "+short(actual[k])+" instead of "+short(expected[k])+".";
  }
  get("source").textContent = local ? "Local capture" : "SQLite FTS5 · Recorded example";
  for (const key of ["settings","modes","link","next"]) get(key).hidden = local;
  get("reset").hidden = !local;
  get("guided").setAttribute("aria-pressed","false");
  get("full").setAttribute("aria-pressed","false");
  get("message").textContent = "";
  get("finding").textContent = !possible.length ? "No configuration fits" : missing ? "Evidence missing" :
    issue ? "One reply disagrees" : reported === -1 ? "Unplanned build" : reported === null ? "Build unknown" :
    !ready ? "Build mismatch" : found === 3 ? "Both changes match" : profiles[found]+" matches";
  const observed = d.observed.filter(Boolean).length;
  get("detail").textContent = found !== null ?
    profiles[found]+" · "+(observed-wrong[found])+" of "+d.queries.length+" replies match in rank order." :
    possible.length ? possible.length+" configurations still fit. Complete the missing queries." :
    "Every case exceeds the allowed number of wrong replies. Check the reference rankings.";
  get("diff").hidden = false;
  get("diff").textContent = ready ? "The reported build agrees. Confirm live worker versions before rollout." :
    reported === -1 ? "Hold. Commit "+d.build.commit.slice(0,7)+" is outside the two planned revisions." :
    reported === null ? "Hold. The capture has no independent build ID." :
    issue ? disagreement :
    missing ? "Hold. Collect the missing responses." : "Hold. Check the build ID and scorer against the route.";
  const fault = get("fault").value;
  get("next").textContent = fault === "build" ? "Use planned build" : fault === "clean" ? "Try another build" :
    fault === "missing" ? "Restore reply" : "Repeat the query";
  const fixture = searchReleases[d.depth];
  get("cost").textContent = local ?
    d.queries.length+" queries · top "+d.depth+" · wrong replies allowed for diagnosis "+d.errors :
    "Smallest set from "+fixture.pool+" queries · "+fixture.clean+" with clean replies or "+d.queries.length+" with one wrong reply.";
  const list = get("checklist");
  list.replaceChildren();
  const ref = found ?? (reported !== null && reported>=0 ? reported : 3);
  function select(i) {
    for (const [j,button] of [...list.children].entries()) button.setAttribute("aria-pressed",String(i===j));
    get("inspect").textContent = d.queries[i];
    const view = get("returned"), actual = d.observed[i], reference = d.ranks[i][ref];
    view.replaceChildren(node("p","Returned paths compared with "+profiles[ref].toLowerCase(),"hint"));
    if (!actual) view.append(node("p","No response recorded","missing"));
    for (let k=0;k<Math.max(actual?.length || 0,reference.length);k++) {
      const path = actual?.[k], expected = reference[k];
      const row = node("div",undefined,"path");
      row.append(node("span",k+1));
      const paths = node("div");
      if (actual) paths.append(node("samp",path || "No result"));
      if (!actual || path!==expected) {
        row.classList.add("mismatch");
        paths.append(node("span","Expected "),node("samp",expected || "no result"));
      }
      row.append(paths);
      view.append(row);
    }
    if (!reference.length && actual && !actual.length) view.append(node("p","Both returned zero results."));
  }
  let first = -1;
  d.queries.forEach((q,i) => {
    const reply = d.observed[i], matches = equalHits(reply,d.ranks[i][ref]);
    const b = node("button");
    b.type="button";
    if (!matches && first===-1) first=i;
    b.append(node("samp",q),node("span",!reply ? "Missing" : matches ? "Match" : "Differs", matches ? "" : "flag"));
    b.onclick=()=>select(i);
    list.append(b);
  });
  select(Math.max(0,first));
  get("revisions").textContent = "Base "+d.commits[0].slice(0,7)+" · Candidate "+d.commits[1].slice(0,7)+
    (d.build ? " · Reported "+d.build.commit.slice(0,7)+" · "+d.build.scorer+" scorer" : " · Build unavailable")+
    (possible.length>1 ? ". Possible cases include "+possible.map(c=>profiles[c].toLowerCase()).join(", ")+".":"");
}
