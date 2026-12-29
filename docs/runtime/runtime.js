"use strict";

// All imported values are text or bounded numbers. Model files never enter this page.
const el = id => document.getElementById(id);
const element = (name, text, css) => {
  const n = document.createElement(name);
  if (text != null) n.textContent = text;
  if (css) n.className = css;
  return n;
};
const graphic = (tag, attrs) => {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k,v] of Object.entries(attrs)) n.setAttribute(k, v);
  return n;
};
const identifierPattern = /^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$/;
const version = /^[a-zA-Z0-9][a-zA-Z0-9.+_-]{0,63}$/;
const digest = /^[a-f0-9]{64}$/;
const size = (v, min, max) => Number.isInteger(v) && v >= min && v <= max;
const finite = (n, max = 1e9) => Number.isFinite(n) && n >= 0 && n <= max;
const matches = (v, pattern) => typeof v === "string" && pattern.test(v);
function expect(ok, message = "Invalid runtime capture. Use JSON from the local capture script.") {
  if (!ok) throw new Error(message);
}
function exact(obj, fields) {
  const keys = fields.split(" ");
  expect(obj && typeof obj === "object" && !Array.isArray(obj));
  expect(Object.keys(obj).length === keys.length && keys.every(k=>Object.hasOwn(obj,k)));
}
function parse(raw) {
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch {
    throw new Error("The file is not valid JSON. Open the generated runtime capture.");
  }
  // JSON.parse keeps the last value for repeated keys. Count key tokens as well
  // as surviving keys to catch duplicates, including escaped spellings.
  let fields = 0;
  const queue = [parsed];
  while (queue.length) {
    const item = queue.pop();
    if (item && typeof item === "object") {
      if (!Array.isArray(item)) fields += Object.keys(item).length;
      for (const value of Object.values(item)) queue.push(value);
    }
  }
  expect((raw.match(/"(?:[^"\\]|\\.)*"\s*:/g) || []).length === fields, "Repeated JSON fields are not allowed.");
  return parsed;
}
function checkCapture(r) {
  exact(r,"format target cpu flags provider threads warmups old new checks");
  expect(["stratum.runtime.v1","stratum.control.v1"].includes(r.format) && r.provider === "CPUExecutionProvider");
  expect(matches(r.target,identifierPattern) && matches(r.cpu,/^[a-zA-Z0-9().,+@_ -]{1,120}$/));
  expect(Array.isArray(r.flags) && r.flags.length<=24 && r.flags.every(f=>matches(f,version)));
  expect(size(r.threads,1,64) && size(r.warmups,1,100));
  for (const w of [r.old,r.new]) {
    exact(w,"version python module native build origin");
    expect(matches(w.version,version) && matches(w.python,version));
    expect([w.native,w.module,w.build].every(s=>matches(s,digest)));
    expect(["distribution","unverified"].includes(w.origin));
  }
  if (isControl(r)) expect(buildKey(r.old)===buildKey(r.new),"Control workers must be identical.");
  else expect(r.old.version!==r.new.version && r.old.native!==r.new.native && r.old.python===r.new.python,
    "Capture two different runtime builds with the same Python version.");
  expect(Array.isArray(r.checks) && r.checks.length===2);
  for (const c of r.checks) {
    exact(c,"name model inputs batch old_ms new_ms max_error reference_error normalized rankings_match old_hot_op new_hot_op");
    expect(matches(c.model,digest) && matches(c.inputs,digest) && size(c.batch,1,1024));
    expect(finite(c.max_error) && [c.old_hot_op,c.new_hot_op].every(s=>s===null||matches(s,identifierPattern)));
    for (const xs of [c.old_ms,c.new_ms]) {
      expect(Array.isArray(xs) && size(xs.length,5,200) && xs.length===r.checks[0].old_ms.length &&
        xs.every(n=>finite(n,600000)&&n>0), "Each workload needs the same 5–200 pairs of positive timings.");
    }
  }
  const [a,b] = r.checks;
  if (a.name === "plain" && b.name === "transposed") {
    expect(a.inputs===b.inputs && a.model!==b.model &&
      r.checks.every(c=>c.batch===16 && finite(c.reference_error) && c.normalized===null && c.rankings_match===null));
  } else {
    expect(a.name==="single" && b.name==="batch" && a.batch===1 && b.batch>=3);
    expect(a.model===b.model && a.inputs!==b.inputs && a.rankings_match===null && typeof b.rankings_match==="boolean");
    expect(r.checks.every(c=>c.reference_error===null && typeof c.normalized==="boolean"));
  }
}
const isControl=r=>r.format==="stratum.control.v1";
const buildKey=b=>JSON.stringify([b.version,b.python,b.module,b.native,b.build,b.origin]);
const hostKey=r=>JSON.stringify([r.target,r.cpu,r.threads,r.warmups,r.flags.slice().sort()]);
const groupKey=r=>JSON.stringify([hostKey(r),buildKey(r.old),buildKey(r.new)]);
const matchesControl=(c,r,b)=>hostKey(c)===hostKey(r) && buildKey(c.old)===buildKey(b);
function validate(items) {
  items.forEach(checkCapture);
  const upgrades=items.filter(r=>!isControl(r));
  expect(upgrades.length>0,"Include an upgrade measurement with your controls.");
  expect(upgrades.every(r=>r.old.version===upgrades[0].old.version && r.new.version===upgrades[0].new.version),"Upgrade versions must agree.");
  for (const c of items.filter(isControl)) {
    expect(upgrades.some(r=>[r.old,r.new].some(b=>matchesControl(c,r,b))),"Control has no matching machine and build.");
  }
  const key = r => JSON.stringify([r.old.python,r.threads,
    r.checks.map(c=>[c.name,c.model,c.inputs,c.batch])]);
  expect(new Set(items.map(key)).size===1, "Versions, Python, threads, models and inputs must agree across captures.");
  const stable = x => x && typeof x==="object" ? (Array.isArray(x) ? x.map(stable) :
    Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])]))) : x;
  expect(new Set(items.map(x=>JSON.stringify(stable(x)))).size===items.length, "An identical capture cannot count twice.");
}
function good(c) {
  return c.reference_error===null ? c.max_error<=0.001 && c.normalized && c.rankings_match!==false :
    Math.max(c.max_error,c.reference_error)<=0.005;
}
const label = c => ({plain:"Standard",transposed:"Transposed",single:"Single query",batch:"Batch of "+c.batch})[c.name];
const readout = n => n < .001 ? n.toExponential(1) : n.toFixed(n<100 ? 3 : 1);
const metric = () => document.querySelector("[name=metric]:checked").value;
const cached=new WeakMap();
function quantile(xs) {
  if (!cached.has(xs)) cached.set(xs,{});
  const bucket=cached.get(xs);
  if (metric() in bucket) return bucket[metric()];
  return bucket[metric()]=measure(xs);
}
function measure(xs) {
  const sorted=[...xs].sort((a,b)=>a-b);
  const mid=Math.floor(xs.length/2);
  if (metric()==="p95") return sorted[Math.ceil(xs.length*.95)-1];
  return xs.length%2 ? sorted[mid] : (sorted[mid-1]+sorted[mid])/2;
}
const percent = n => (n>0 ? "+" : "") + (Math.abs(n)>999 ? n.toPrecision(3) : n.toFixed(1)) + "%";
const limit = () => Number(el("limit").value);
const requested = () => [...el("targets").querySelectorAll("input:checked:not(:disabled)")].map(i=>i.value);
const targetName = s => ({"Linux-x86_64":"Linux x86-64", "Linux-aarch64":"Linux ARM64",
  "Windows-x86_64":"Windows x64","Darwin-aarch64":"macOS ARM64"})[s] || s;
const validOrigin = r => [r.old,r.new].every(w=>w.origin==="distribution");
let runs=samples, controls=[], studyActive=false, groups=[];
function controlCheck() {
  const counts={bad:0,forward:0,total:0,missing:0,matched:[]};
  if (!controls.length) return counts;
  for (const g of groups) {
    const r=runs[g[0]];
    for (const b of [r.old,r.new]) {
      const matches=controls.filter(c=>matchesControl(c,r,b));
      if (!matches.length) counts.missing++;
      matches.forEach(c=>{
        const deltas=[];
        for (const check of c.checks) {
          const a=quantile(check.old_ms), b=quantile(check.new_ms);
          const noisy=Math.max(a,b)>Math.min(a,b)*(1+limit()/100);
          counts.total++;
          if(b>a*(1+limit()/100)) counts.forward++;
          if (noisy) counts.bad++;
          deltas.push(label(check)+" "+percent((b/a-1)*100)+(noisy?" (unstable)":""));
        }
        counts.matched.push(c.target+" · "+c.cpu+" · "+c.old.version+" · "+deltas.join(", "));
      });
    }
  }
  return counts;
}
let selected=1;
const selectedRun = () => runs[Math.floor(selected/2)];
const selectedCheck = () => selectedRun().checks[selected%2];

function calculate() {
  const missing=requested();
  const rows=runs.map(r=>r.checks.map(c=>{
    const old=quantile(c.old_ms), next=quantile(c.new_ms);
    const max=old*(1+limit()/100);
    const reason=!good(c) ? "output mismatch" : !validOrigin(r) ? "unknown origin" :
      metric()==="p95" && c.old_ms.length<20 ? "insufficient samples" : "";
    return {name:label(c), old, next, max, delta:(next/old-1)*100, reason, over:next>max};
  }));
  let title, reason;
  const list=rows.flat(), failed=rows.filter(group=>group.some(row=>row.over));
  const ctrl=controlCheck();
  const groupResults=groups.map(g=>g.filter(i=>rows[i].some(x=>x.over)).length);
  const worst=list.reduce((a,b)=>a.delta>b.delta?a:b);
  if (list.some(x=>x.reason==="output mismatch") || controls.some(r=>r.checks.some(c=>!good(c)))) {
    title="Outputs differ";
    reason="Review numerical error, vector normalization or ranking before comparing speed.";
  } else if (list.some(x=>x.reason==="unknown origin")) {
    title="Check the loaded build";
    reason="A worker could not match the loaded files to its installed distribution. Recapture in a clean environment.";
  } else if (list.some(x=>x.reason) || (metric()==="p95" && controls.some(r=>r.checks[0].old_ms.length<20))) {
    title="More samples needed";
    reason="Capture at least 20 paired timings per workload to use the 95th percentile.";
  } else if (ctrl.bad) {
    title="Retest on an idle machine";
    reason=ctrl.bad+" of "+ctrl.total+" same-build comparisons exceed the limit in at least one direction. Timing noise could explain the upgrade result.";
  } else if (ctrl.missing) {
    title="Missing controls";
    reason=ctrl.missing+" build and machine combinations need a matching same-build run.";
  } else if (groups.length>1 && failed.length) {
    const unstable=groups.some((g,i)=>groupResults[i]>0 && groupResults[i]<g.length);
    title=unstable?"Repeated runs disagree":failed.length===runs.length?"Over budget":"Machines or builds differ";
    reason=unstable?"Repeat the inconsistent group on an idle machine.":"Check each configuration separately before deciding.";
  } else if (failed.length) {
    title=failed.length===runs.length ? "Over budget" : "The runs disagree";
    reason=worst.name+" took "+worst.delta.toFixed(1)+"% longer in run "+(Math.floor(list.indexOf(worst)/2)+1)+". "+
      (failed.length===runs.length ? "Check the slower workload before upgrading." : "Repeat on an idle machine before deciding.");
  } else if (missing.length) {
    title="Missing evidence";
    reason="All supplied timings fit the budget.";
  } else {
    title="Within budget";
    reason="All "+list.length+" output checks passed and the selected timings fit the limit. This verdict applies only to the measured configurations.";
  }
  if (missing.length) reason+=" Still needed: "+missing.map(targetName).join(", ")+".";
  const breakdown=groups.map((g,i)=>"Group "+(i+1)+" · "+targetName(runs[g[0]].target)+" · "+runs[g[0]].cpu+" · "+groupResults[i]+" of "+g.length+" runs over budget");
  return {title,reason,rows,missing,ctrl,breakdown};
}

const standardTargets=["Windows-x86_64","Linux-aarch64","Darwin-aarch64","Linux-x86_64"];
const requirements=new Set();
function showTargets() {
  const supplied=new Set(runs.map(r=>r.target));
  el("targets").replaceChildren();
  for (const name of new Set([...supplied,...standardTargets])) {
    const input=element("input");
    input.type="checkbox"; input.value=name; input.disabled=supplied.has(name); input.checked=input.disabled || requirements.has(name);
    const badge=element("small",input.disabled ? "Measured" : input.checked ? "Missing" : "Optional");
    input.addEventListener("change",()=>{if(input.checked) requirements.add(name);else requirements.delete(name);badge.textContent=input.checked?"Missing":"Optional";renderDecision();});
    const row=element("label");
    row.append(input,document.createTextNode(targetName(name)),badge);
    el("targets").append(row);
  }
}

function renderDecision() {
  const {title,reason,rows,ctrl,breakdown}=calculate();
  el("finding").textContent=title;
  el("copied").textContent="";
  const summary=runs===samples && rows.length===2 ? "Transposed timings changed by "+percent(rows[0][1].delta)+" and "+percent(rows[1][1].delta)+". " : "";
  el("reason").textContent=summary+reason;
  el("budget").textContent=limit()+"%";
  el("limit").setAttribute("aria-valuetext",limit()+" percent");
  el("unit").textContent=(metric()==="p95" ? "p95" : "Median")+" in ms";
  const controlReport=el("controlReport");
  controlReport.hidden=!ctrl.total && groups.length===1;
  const keepExpanded=controlReport.querySelector("details")?.open;
  controlReport.replaceChildren();
  if (ctrl.total) {
    const count=rows.flat().filter(r=>r.over).length;
    controlReport.append(element("strong",count+" of "+rows.flat().length+" upgrade comparisons over budget"),
      element("p",ctrl.forward+" of "+ctrl.total+" same-build pairs slowed down. The noise check also counts large speedups."));
    const details=element("details");
    details.open=Boolean(keepExpanded);
    details.append(element("summary","Check "+controls.length+" controls"),...ctrl.matched.map(s=>element("p",s)));
    controlReport.append(details);
  }
  if(groups.length>1) controlReport.append(...breakdown.map(s=>element("p",s)));
  const scale=Math.max(10,limit(),...rows.flat().map(r=>Math.abs(r.delta)))*1.04;
  const current=el("runs").querySelectorAll(".measurement");
  if(current.length===rows.length*2 && el("runs").dataset.metric===metric()){
    rows.flat().forEach((r,index)=>{
      const b=current[index],end=150+r.delta/scale*150;
      b.setAttribute("aria-label","Run "+(1+Math.floor(index/2))+" "+r.name+", "+readout(r.old)+" to "+readout(r.next)+" milliseconds, "+
        (r.reason || (percent(r.delta)+(r.over?", over budget":", within budget"))));
      const bar=b.querySelector("rect"), mark=b.querySelector(".marker");
      bar.setAttribute("x",Math.min(150,end));
      bar.setAttribute("width",Math.abs(end-150));
      bar.setAttribute("class",r.over?"slow":"newbar");
      for(const k of ["x1","x2"])mark.setAttribute(k,150+limit()/scale*150);
      b.querySelector(".delta").classList.toggle("bad",!!(r.over||r.reason));
    });
    return;
  }
  el("runs").dataset.metric=metric();
  const sections=rows.map((group,i)=>{
    const section=element("div",null,"group");
    section.append(element("h3",(groups.length>1?"Group "+(groups.findIndex(g=>g.includes(i))+1)+" · ":"")+"Run "+(i+1)+" · "+targetName(runs[i].target)+" · "+runs[i].checks[0].old_ms.length+" pairs each"));
    group.forEach((r,j)=>{
      const index=i*2+j;
      const button=element("button",null,"measurement");
      button.setAttribute("aria-pressed",String(selected===index));
      button.setAttribute("aria-label","Run "+(i+1)+" "+r.name+", "+readout(r.old)+" to "+readout(r.next)+" milliseconds, "+
        (r.reason || (percent(r.delta)+(r.over?", over budget":", within budget"))));
      const svg=graphic("svg",{viewBox:"0 0 300 30",preserveAspectRatio:"none","aria-hidden":"true"});
      const end=150+r.delta/scale*150;
      svg.append(graphic("line",{x1:150,x2:150,y1:0,y2:30,class:"zero"}),
        graphic("rect",{x:Math.min(150,end),y:6,width:Math.abs(end-150),height:18,rx:2,class:r.over?"slow":"newbar"}),
        graphic("line",{x1:150+limit()/scale*150,x2:150+limit()/scale*150,y1:0,y2:30,class:"marker"}));
      const values=element("span",readout(r.old),"numbers");
      values.append(element("span",readout(r.next)));
      const suffix=element("span",r.reason ? "Check" : percent(r.delta),"delta"+(r.over||r.reason?" bad":""));
      button.append(element("span",r.name,"name"),svg,values,suffix);
      button.addEventListener("click",()=>choose(index,true));
      section.append(button);
    });
    return section;
  });
  el("runs").replaceChildren(...sections);
  el("noise").hidden=studyActive || controls.length>0 || runs!==samples;
  el("calibrationNote").textContent=ctrl.total?"A control compares identical builds in both directions.":"No same-build controls included. "+(runs===samples?"Try the recorded study to see timing noise.":"Add matching controls to check timing noise.");
}

function choose(index,jump=false) {
  selected=index;
  el("select").value=String(index);
  document.querySelectorAll(".measurement").forEach((b,i)=>b.setAttribute("aria-pressed",String(i===index)));
  const r=selectedRun(), c=selectedCheck();
  el("hardware").textContent=r.cpu+" · "+r.threads+" CPU thread"+(r.threads===1?"":"s")+" · "+r.warmups+" warmups · "+c.old_ms.length+" paired timings";
  const evidence=el("evidence");
  evidence.replaceChildren();
  const info=(what,detail)=>evidence.append(element("dt",what),element("dd",detail));
  info("Platform",r.target+" · Python "+r.old.python+" · "+r.provider);
  info("CPU flags",r.flags.join(", ")||"No listed flags");
  info("Model SHA-256",c.model);
  info("Input ID",c.inputs);
  for (const build of [r.old,r.new]) {
    info("Version "+build.version,build.origin==="distribution"?"Module and extension found in installed file list":"Unverified origin");
    for (const [key,keyLabel] of [["module","Python SHA-256"],["native","Extension SHA-256"],["build","Build info SHA-256"]]) info(keyLabel,build[key]);
  }
  const result=good(c)?"Matched. ":"Review required. ";
  el("outputs").textContent=result+"Maximum absolute change "+c.max_error.toPrecision(3)+". "+
    (c.reference_error!==null ? "Largest error against FP32 was "+c.reference_error.toPrecision(3)+" (limit 0.005).":
     "Maximum allowed change 0.001. "+(c.normalized?"Vectors normalized.":"Normalization failed.")+
     (c.rankings_match===null?"":c.rankings_match?" Top document order matched.":" Top document order changed."));
  el("profile").textContent=(c.old_hot_op||c.new_hot_op) ?
    "Highest accumulated operator time in separate profiles: "+(c.old_hot_op||"unknown")+" before, "+(c.new_hot_op||"unknown")+" after. Operator names do not identify the underlying kernel." :
    "No separate operator profile was recorded.";
  el("pair").max=c.old_ms.length;
  el("pair").value=c.old_ms.indexOf(Math.max(...c.old_ms))+1;
  draw();
  if(jump) {
    el("select").focus({preventScroll:true});
    document.querySelector(".inspect").scrollIntoView({block:"start"});
  }
}

const left=55, topY=13, bottomY=185;
function plotY(c,value) {
  const max=Math.max(...c.old_ms,...c.new_ms);
  return bottomY-(bottomY-topY)*value/max;
}
function pointX(i,n) {return left+8+i*(el("trace").clientWidth-left-16)/(n-1);}
function draw() {
  if (!runs.length) return;
  const c=selectedCheck(), svg=el("trace");
  const max=Math.max(...c.old_ms,...c.new_ms);
  svg.replaceChildren();
  for (const pct of [0,.25,.5,.75,1]) {
    const y=plotY(c,max*pct);
    const axis=graphic("text",{x:left-4,y:y+4,"text-anchor":"end",class:"axis"});
    axis.textContent=Number((max*pct).toPrecision(2)).toString();
    svg.append(axis,graphic("line",{x1:left,y1:y,x2:svg.clientWidth,y2:y,class:"gridline"}));
  }
  for (const key of ["old","new"]) {
    const points=c[key+"_ms"].map((n,i,arr)=>pointX(i,arr.length)+","+plotY(c,n)).join(" ");
    svg.append(graphic("polyline",{points,class:"plot "+key}));
  }
  svg.append(graphic("g",{id:"cursor"}));
  drawPair();
}
function drawPair() {
  const c=selectedCheck(), i=Number(el("pair").value)-1, x=pointX(i,c.old_ms.length);
  const g=el("cursor");
  g.replaceChildren(graphic("line",{x1:x,x2:x,y1:topY,y2:bottomY,class:"cursor"}));
  el("pairValue").textContent="Pair "+(i+1)+" of "+c.old_ms.length;
  for (const key of ["old","new"]) {
    const ms=c[key+"_ms"][i];
    g.append(graphic("circle",{cx:x,cy:plotY(c,ms),r:5,class:"dot "+key}));
    el(key+"Value").textContent=selectedRun()[key].version+" · "+readout(ms)+" ms";
  }
  el("pair").setAttribute("aria-valuetext",document.querySelector(".readout").innerText);
}

function apply(items) {
  validate(items);
  studyActive=items===recordedStudy;
  controls=items.filter(isControl);
  runs=controls.length?items.filter(r=>!isControl(r)):items;
  const buckets=new Map();
  runs.forEach((r,i)=>{
    const key=groupKey(r);
    if(!buckets.has(key)) buckets.set(key,[]);
    buckets.get(key).push(i);
  });
  groups=Array.from(buckets.values());
  el("study").hidden=studyActive;
  const first=runs[0], fixture=runs===samples, count=runs.length;
  el("reset").hidden=fixture;
  el("share").hidden=!fixture && !studyActive;
  el("versions").textContent=first.old.version+" → "+first.new.version;
  el("source").textContent=(fixture?"Recorded example":studyActive?"Recorded controls":"Local captures")+" · "+count+" run"+(count===1?"":"s")+" · "+
    (first.checks[0].name==="plain"?"FP16 matrix multiplication":"384-dimensional embeddings");
  el("oldKey").textContent=first.old.version;
  el("newKey").textContent=first.new.version;
  el("select").replaceChildren(...runs.flatMap((r,i)=>r.checks.map((c,j)=>{
    const option=element("option","Run "+(i+1)+" · "+label(c));
    option.value=String(2*i+j);
    return option;
  })));
  el("runs").replaceChildren();
  showTargets();
  renderDecision();
  choose(1);
}

for(const id of ["noise","study"]) el(id).addEventListener("click",()=>{
  el("error").hidden=true;
  apply(recordedStudy);
  el("limit").focus({preventScroll:true});
  el("limit").scrollIntoView({block:"center"});
});
const input=el("input");
el("open").addEventListener("click",()=>input.click());
el("reset").addEventListener("click",()=>{el("error").hidden=true;apply(samples);});
input.addEventListener("change",async()=>{
  if (!input.files.length) return;
  const files=Array.from(input.files);
  input.value="";
  el("noise").disabled=el("study").disabled=el("open").disabled=el("reset").disabled=true;
  try {
    expect(files.length<=16 && files.every(f=>f.size<=128*1024),"Open up to 16 JSON files of 128 KiB each.");
    const items=await Promise.all(files.map(async file=>parse(await file.text())));
    apply(items);
    el("error").hidden=true;
  } catch(error) {
    el("error").textContent=error.message+" Previous review retained.";
    el("error").hidden=false;
  } finally {
    el("noise").disabled=el("study").disabled=el("open").disabled=el("reset").disabled=false;
  }
});
document.querySelectorAll("[name=metric]").forEach(n=>n.addEventListener("change",renderDecision));
el("limit").addEventListener("input",renderDecision);
el("select").addEventListener("change",()=>choose(Number(el("select").value)));
el("pair").addEventListener("input",drawPair);
function scrub(event) {
  const plot=el("trace"), n=selectedCheck().old_ms.length;
  const fraction=(event.clientX-plot.getBoundingClientRect().left-left-8)/(plot.clientWidth-left-16);
  el("pair").value=1+Math.round((n-1)*Math.max(0,Math.min(1,fraction)));
  drawPair();
}
el("trace").addEventListener("pointermove",scrub);
el("trace").addEventListener("pointerdown",scrub);
new ResizeObserver(draw).observe(el("trace"));
function download(content,name,type) {
  const anchor=element("a");
  const url=URL.createObjectURL(new Blob([content],{type}));
  anchor.download=name;
  anchor.href=url;
  anchor.click();
  window.setTimeout(()=>URL.revokeObjectURL(url),2000);
}
el("save").addEventListener("click",()=>download(JSON.stringify(selectedRun(),null,2),"stratum-run-"+(Math.floor(selected/2)+1)+".json","application/json"));
el("download").addEventListener("click",()=>{
  const {title,reason,rows,ctrl,breakdown}=calculate();
  const lines=["## ONNX Runtime "+runs[0].old.version+" → "+runs[0].new.version,"",
    "**"+title+"**. "+reason,"",
    (runs===samples?"Recorded Stratum example":studyActive?"Recorded noise study":"Local captures")+" · "+metric()+" · +"+limit()+"% allowed",""];
  lines.push(...breakdown,"",ctrl.total?"Same-build controls · "+ctrl.bad+" of "+ctrl.total+" unstable · "+ctrl.missing+" unmatched":"No controls supplied.",...ctrl.matched,"");
  rows.forEach((set,i)=>{
    const r=runs[i];
    lines.push("### Run "+(i+1)+" · "+r.target,r.cpu+" · "+r.threads+" CPU thread(s) · "+r.warmups+" warmups · "+r.checks[0].old_ms.length+" pairs each","");
    for(const x of set) lines.push("- "+x.name+" · "+readout(x.old)+" → "+readout(x.next)+" ms · "+percent(x.delta)+" · "+(x.reason||(x.over?"over budget":"within budget")));
    lines.push("","Python "+r.old.python+" · "+r.provider,"","Extension SHA-256","",r.old.native+" → "+r.new.native,"");
  });
  lines.push("Results describe these inputs and machines only. Package paths were checked against the worker's installation metadata. The report is user-supplied evidence.");
  download(lines.join("\n")+"\n","stratum-review.md","text/markdown");
});

function restoreReview() {
  const q=new URLSearchParams(location.search);
  const budget=q.get("limit");
  if (/^(?:[0-9]{1,2}|100)$/.test(budget)) el("limit").value=budget;
  if(q.get("metric")==="p95") document.querySelector("[value=p95]").checked=true;
  for(const target of q.getAll("require")){
    if (standardTargets.includes(target)) requirements.add(target);
  }
  apply(q.get("study")==="1" ? recordedStudy : samples);
  const index=Number(q.get("measurement"));
  if(q.has("measurement") && Number.isInteger(index) && index>=0 && index<runs.length*2) choose(index);
}
el("share").addEventListener("click",async()=>{
  if (runs!==samples && !studyActive) return;
  const url=new URL(location.pathname,location.origin);
  url.searchParams.set("limit",String(limit()));
  url.searchParams.set("metric",metric());
  url.searchParams.set("measurement",String(selected));
  if(studyActive) url.searchParams.set("study","1");
  for(const target of requirements){
    if (standardTargets.includes(target)) url.searchParams.append("require",target);
  }
  try {
    await navigator.clipboard.writeText(url.href);
    el("copied").textContent="Example link copied";
  } catch {
    el("copied").textContent=url.href;
  }
});
restoreReview();
