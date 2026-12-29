/* Local records only. Never render report strings as markup or accept a supplied verdict. */
"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const text = (id, label) => { $(id).textContent = label; };
  const label = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/;
  const symbol = /^[a-zA-Z_][a-zA-Z0-9_.]{0,159}$/;
  const hex = /^[a-f0-9]{64}$/;
  const integer = n => Number.isSafeInteger(n) && n >= 1 && n <= 1e6;
  const safe = (s, re=label) => typeof s === "string" && re.test(s);
  const optional = (v, fn) => v == null || fn(v);
  const list = (arr, limit) => Array.isArray(arr) && arr.length <= limit;
  function guard(ok) {
    if (!ok) throw new Error("Use the original Stratum run or runner plan JSON. This file has an invalid or missing field.");
  }
  function keys(obj, allowed) {
    guard(obj && typeof obj === "object" && !Array.isArray(obj) &&
      Object.keys(obj).every(k => allowed.split(" ").includes(k)));
  }
  function validate(report) {
    guard(report && safe(report.release));
    const unique = new Set();
    if (report.format === "stratum.run.v1") {
      keys(report,"format release job image process attempt wheel checks");
      guard(safe(report.job) && safe(report.image) && safe(report.process) && integer(report.attempt) &&
        optional(report.wheel, x=>safe(x,hex)) && list(report.checks,1000) && report.checks.length);
      for (const c of report.checks) {
        keys(c,"id mode module symbol outcome location line file verified wheel_file");
        guard(safe(c.id) && !unique.has(c.id) && safe(c.module,symbol) && safe(c.symbol,symbol) &&
          ["wheel","installed","source","editable"].includes(c.mode) &&
          (c.mode !== "wheel" || report.wheel) &&
          ["passed","failed","skipped","incomplete"].includes(c.outcome) &&
          ["checkout","install","mixed","other","unseen"].includes(c.location) &&
          optional(c.line,integer) && optional(c.file,v=>safe(v,hex)) &&
          optional(c.wheel_file,v=>safe(v,hex)) && typeof c.verified === "boolean");
        unique.add(c.id);
      }
    } else {
      keys(report,"format release previous rows");
      guard(report.format === "stratum.plan.v1" && optional(report.previous,x=>safe(x)) &&
        list(report.rows,1000) && report.rows.length);
      let total = 0;
      for (const row of report.rows) {
        keys(row,"id status lost evidence next_job choices");
        guard(safe(row.id) && !unique.has(row.id) && ["gap","ready","unknown"].includes(row.status) &&
          ["unverified","confirmed","conflict"].includes(row.evidence) && typeof row.lost === "boolean" &&
          optional(row.next_job,x=>safe(x)) && list(row.choices,256));
        unique.add(row.id);
        total += row.choices.length;
        guard(total <= 10000);
        const jobs = new Set();
        for (const j of row.choices) {
          keys(j,"job image attempt reason trusted cost result");
          guard(safe(j.job) && !jobs.has(j.job) && safe(j.image) && integer(j.cost) && integer(j.attempt) &&
            safe(j.reason,/^[A-Za-z0-9., +_-]{1,4250}$/) && typeof j.trusted === "boolean" &&
            optional(j.result,r=>safe(r,/^(passed|failed|skipped|incomplete) \/ (match|unknown|mismatch)$/)));
          jobs.add(j.job);
        }
        const eligible = row.choices.filter(j=>j.reason === "eligible");
        guard(row.status === (eligible.length ? "ready" : row.choices.some(j=>j.reason === "unknown") ? "unknown" : "gap"));
        guard(!row.lost || row.status === "gap");
        guard(!row.next_job || eligible.some(j=>j.trusted && j.job === row.next_job && !j.result));
        guard(row.evidence !== "confirmed" || eligible.some(j=>j.trusted && j.result === "passed / match"));
      }
    }
    return report;
  }
  const locationNames = {checkout:"Checkout",install:"Installed",other:"Other path",mixed:"Both paths",unseen:"Unseen"};
  function origin(c) {
    if (c.location === "unseen") return "unknown";
    if (c.location !== (["source","editable"].includes(c.mode) ? "checkout" : "install")) return "mismatch";
    if (!c.verified || !c.file || !c.line) return "unknown";
    if (c.mode === "wheel" && c.file !== c.wheel_file) return c.wheel_file ? "mismatch" : "unknown";
    return "match";
  }
  const total = (items,test) => items.filter(test).length;
  function packet(run) {
    const states = run.checks.map(origin);
    const count = x => total(states,y=>x===y);
    return {schema:"stratum.origin.v1",release:run.release,attempt:run.attempt,
      verdict:count("mismatch")?"mismatch":count("unknown")?"unknown":"match",
      matched:count("match"),mismatched:count("mismatch"),unknown:count("unknown")};
  }
  function examplePlan() {
    const key = $("cuda").value;
    const gpu = $("gpu").checked;
    const row = (id,job,image,reason,cost) => ({
      id,status:reason==="eligible"?"ready":reason==="unknown"?"unknown":"gap",
      lost:reason!=="eligible" && reason!=="unknown",evidence:"unverified",
      next_job:reason==="eligible"?job:null,
      choices:[{job,image,attempt:1,reason,trusted:true,cost,result:null}]
    });
    return {format:"stratum.plan.v1",release:"v2",previous:"v1",rows:[
      row("mixed-precision","cpu",key==="12"?"toolkit12.9":key==="13"?"toolkit13.4":"undetected",
        key==="12"?"requires CUDA 13.0+":key==="13"?"eligible":"unknown",1),
      row("attention","gpu",gpu?"sm100":"sm90",gpu?"eligible":"missing sm100",4)
    ]};
  }
  function el(tag, value="", cls="") {
    const item = document.createElement(tag);
    item.textContent = value;
    if (cls) item.className = cls;
    return item;
  }
  const cap = s => s[0].toUpperCase()+s.slice(1);
  let selected="checkout", active, page=0, generation=0;
  const pageSize=12;
  function drawRows() {
    const plan=active.format==="stratum.plan.v1";
    const items=plan?active.rows:active.checks;
    const start=page*pageSize;
    $("rows").replaceChildren();
    items.slice(start,start+pageSize).forEach(c=>{
      const entry=el("details","","record");
      const heading=el("summary");
      entry.append(heading);
      heading.append(el("code",c.id));
      if (plan) {
        const status=c.lost?"Lost last runner":cap(c.status);
        heading.append(el("span",status),el("span",c.next_job?"Try "+c.next_job:"No job suggested","muted"),
          el("span",cap(c.evidence),c.evidence==="confirmed"?"match":c.evidence==="conflict"?"mismatch":"unknown"));
        for (const j of c.choices) {
          entry.append(el("p", j.job+" · "+j.image+" · attempt "+j.attempt+" · "+
            (j.trusted?"trusted":"untrusted")+" · cost "+j.cost+" · "+j.reason+" · "+(j.result||"no result")));
        }
        if (!c.choices.length) entry.append(el("p","No job selects this check."));
      } else {
        const state=origin(c);
        heading.append(el("span",cap(c.outcome)),el("span",c.mode+" → "+locationNames[c.location],"muted"),el("span",cap(state),state));
        entry.append(el("p",c.module+"."+c.symbol+(c.line?" · line "+c.line:"")+" · process "+active.process));
        entry.append(el("p", c.verified?"Compiled definition matched the entered Python code.":"No verified Python definition for this check."));
        if (c.file) entry.append(el("p","Loaded file SHA-256   "+c.file));
        if (c.wheel_file) entry.append(el("p","Archive member SHA-256   "+c.wheel_file));
        if (active.wheel) entry.append(el("p","Wheel SHA-256   "+active.wheel));
      }
      $("rows").append(entry);
    });
    $("pages").hidden=items.length<=pageSize;
    $("prev").disabled=page===0;
    $("next").disabled=start+pageSize>=items.length;
    text("page",(start+1)+"–"+Math.min(start+pageSize,items.length)+" of "+items.length);
  }
  function route(name,branch,on,wanted) {
    $(branch).classList.toggle("live",on);
    $(name).classList.toggle("live",on);
    $(name).querySelector("span").textContent = on ? (wanted?"Called here":"Unexpected call") : (wanted?"Expected":"No call seen");
  }
  function showRun(run, custom) {
    const rows=run.checks, info=packet(run);
    const passed=total(rows,c=>c.outcome==="passed");
    const focus=rows.find(c=>origin(c)===info.verdict)||rows[0];
    const source=["source","editable"].includes(focus.mode);
    const why=info.verdict==="mismatch"?"The observed location or file differs from the release policy. Inspect the affected check before trusting this run.":
      info.verdict==="unknown"?"At least one expected definition lacks evidence. Check the symbols and record inside the process that runs the test.":
      "The observed definitions match their requested origins. Test outcomes are reviewed separately.";
    const messages={
      checkout:["The checkout won.","Python found the source directory first. Both assertions passed without calling the installed copy."],
      isolated:["The wheel was exercised.","Both definitions ran from the install directory. Each file matched the corresponding wheel member."],
      unseen:["The trace is incomplete.","The policy requested two different names. The tests passed but neither requested definition was observed."]
    };
    const result=custom?[{mismatch:"Origin mismatch",match:"Origins match",unknown:"Evidence incomplete"}[info.verdict],why]:messages[selected];
    text("context",(custom?"Local run":"Recorded example · Rankkit")+" · "+run.release+" · "+run.job+" · "+run.image+" · attempt "+run.attempt);
    document.querySelector(".paper").dataset.state=info.verdict;
    text("count",passed+" of "+rows.length+" checks passed · "+info.matched+" origins verified");
    text("verdict",result[0]); text("why",result[1]);
    text("try",selected==="checkout"?"Try install only":"Compare checkout first");
    text("node",focus.id);text("methodName",focus.module+"."+focus.symbol);
    route("source","local",["checkout","mixed"].includes(focus.location),source);
    route("install","dist",["install","mixed"].includes(focus.location),!source);
    text("heading","Definition evidence");
    text("hint","Expected origin and observed location for each check. Expand a row to inspect its evidence.");
  }
  function showPlan(report,custom) {
    const rows=report.rows;
    const gaps=total(rows,r=>r.status==="gap");
    const pending=total(rows,r=>r.status==="unknown");
    const conflicts=total(rows,r=>r.evidence==="conflict");
    const ready=rows.length-gaps-pending;
    const lost=total(rows,r=>r.lost);
    const verified=total(rows,r=>r.evidence==="confirmed");
    document.querySelector(".paper").dataset.state=gaps||conflicts?"mismatch":pending?"unknown":"match";
    text("context",(custom?"Local runner plan":"Fictional runner plan")+(report.previous?" · "+report.previous+" → ":" · ")+report.release);
    text("count",ready+" of "+rows.length+" eligible · "+verified+" confirmed");
    text("verdict",conflicts?"Conflicting execution evidence":lost?lost+(lost===1?" check lost its last runner":" checks lost their last runner"):
      gaps?"Missing runners":pending?"Eligibility is uncertain":"All checks have a runner");
    text("why",custom?"Inspect why each job qualifies. Suggestions use the lowest declared cost among eligible, trusted jobs without a result.":
      "Mixed precision needs CUDA 13.0 or later. Attention needs SM100. A compatible job still needs a matching run.");
    text("try","Restore both runners");
    $("try").hidden=custom||(!gaps&&!pending);
    text("heading","Runner eligibility");
    text("hint","Expand a check to see selected jobs, costs, requirements and results.");
  }
  function render(customReport=null) {
    const custom=customReport!==null;
    active=validate(customReport || (selected==="plan"?examplePlan():originSamples[selected]));
    const plan=active.format==="stratum.plan.v1";
    page=0;
    $("error").hidden=true;
    text("confirmation","");
    $("close").hidden=!custom;
    $("plan").hidden=custom;
    $("plan").setAttribute("aria-pressed",String(plan));
    document.querySelectorAll("[data-sample]").forEach(b=>b.setAttribute("aria-pressed",String(!custom&&b.dataset.sample===selected)));
    $("map").hidden=plan;
    $("runner").hidden=!plan||custom;
    document.querySelector(".paper").classList.toggle("wide",plan&&custom);
    $("try").hidden=custom;
    $("handoff").hidden=$("bridge").hidden=plan;
    if (plan) showPlan(active,custom); else showRun(active,custom);
    drawRows();
  }
  function choose(sample) {
    generation++;
    selected=sample; render();
  }
  document.querySelectorAll("[data-sample]").forEach(b=>b.addEventListener("click",()=>choose(b.dataset.sample)));
  $("plan").onclick=()=>choose("plan");
  $("close").onclick=()=>{choose("checkout");$("open").focus();};
  $("cuda").onchange=$("gpu").onchange=()=>choose("plan");
  $("try").onclick=()=>{
    if(selected==="plan"){
      $("cuda").value="13";$("gpu").checked=true;choose("plan");$("cuda").focus();
    } else choose(selected==="checkout"?"isolated":"checkout");
  };
  for (const id of ["prev","next"]) $(id).onclick=()=>{
    page+=id==="prev"?-1:1;drawRows();$("rows").querySelector("summary").focus();
  };
  $("open").onclick=()=>$("file").click();
  $("file").onchange=async()=>{
    const file=$("file").files[0]; if(!file) return;
    $("file").value="";
    const readGeneration=++generation;
    $("open").disabled=true;
    try{
      if(file.size>4*1024*1024) throw new Error("This file exceeds 4 MiB. Split the checks across smaller jobs.");
      const raw=await file.text();
      if(readGeneration!==generation) return;
      const record=JSON.parse(raw);
      guard(record && typeof record === "object");
      render(record);
    }catch(err){
      if(readGeneration===generation){
        text("error",err instanceof SyntaxError?"Cannot read this JSON. Choose a complete run or runner plan.":err.message);
        $("error").hidden=false;
      }
    }finally{$("open").disabled=false;}
  };
  function download(data,name) {
    const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
    const link=el("a");link.href=url;link.download=name;
    document.body.append(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
    text("confirmation","Requested download of "+name+".");
  }
  $("handoff").onclick=()=>download(packet(active),"stratum-origin-"+active.release+".json");
  $("save").onclick=()=>download(active,active.format==="stratum.run.v1"?"stratum-run.json":"stratum-plan.json");
  render();
})();
