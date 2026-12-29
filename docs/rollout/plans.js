"use strict";

// A plan stores both merged ranking orders, never a 65,536-row result table.
const PLAN = "stratum.rollout.v2";
function validatePlan(data) {
  fields(data,"format observed plan");
  fields(data.plan,"layout queries ranks shards");
  fields(data.observed,"layout rankers results");
  const {layout,queries,ranks,shards} = data.plan;
  const {rankers,results} = data.observed;
  const label = value => typeof value === "string" && /^[A-Za-z0-9_.-]{1,80}$/.test(value);
  for (const info of [layout,data.observed.layout]) {
    fields(info,"cache current old placement route snapshot tie_break");
    requireValid(Object.values(info).every(label) && info.old !== info.current);
  }
  requireValid(Array.isArray(rankers) && rankers.every(label));
  requireValid(id(shards) && shards >= 1 && shards <= 16);
  requireValid(Array.isArray(queries) && queries.length && queries.length <= 8 &&
    queries.every(id) && new Set(queries).size === queries.length);
  vector(ranks,queries.length);
  vector(results,queries.length);
  const placement = new Map();
  ranks.forEach((rows,i)=>{
    requireValid(Array.isArray(rows) && rows.length >= 10 && rows.length <= 256);
    const versions = new Map();
    for (const row of rows) {
      vector(row,3);
      const [doc,shard,version] = row;
      requireValid(row.every(id) && shard < shards && version <= 1);
      requireValid(!placement.has(doc) || placement.get(doc) === shard);
      placement.set(doc,shard);
      const bit = 1 << version, previous = versions.get(doc) || 0;
      requireValid(!(previous & bit));
      versions.set(doc,previous | bit);
    }
    requireValid([...versions.values()].every(n=>n === 3));
    if (results[i] !== null) {
      vector(results[i],5);
      normalize(results[i],2 ** 31);
    }
  });
  return data;
}

function ranked(rows, mask) {
  const hits = [];
  for (const [doc,shard,version] of rows) {
    if (((mask >>> shard) & 1) === version) hits.push(doc);
    if (hits.length === 5) break;
  }
  return hits.sort((a,b)=>a-b);
}

function simulate(plan, mask, omit) {
  const {current,old} = plan.layout;
  const results = plan.ranks.map((rows,i)=>plan.queries[i] === omit ? null : ranked(rows,mask));
  return {format:PLAN,plan,observed:{layout:plan.layout,rankers:[current,old],results}};
}

function inspectPlan({plan,observed}) {
  const {layout,queries,shards,ranks} = plan;
  const {results,rankers} = observed;
  const modeled = 1 << shards;
  if (Object.keys(layout).some(key=>layout[key] !== observed.layout[key]) ||
      !rankers.length || !rankers.every(v=>v === layout.current || v === layout.old)) {
    return {unverified:true,matches:[],index:-1,count:0,modeled};
  }

  const matches = [], missing = [], tested = [];
  // Normalize once. As soon as a candidate outside the observed membership
  // reaches the top five, discard this state without sorting a temporary array.
  queries.forEach((q,i)=>{
    if (results[i] === null) missing.push(i);
    else tested.push(ranks[i].map(([doc,shard,version])=>
      [1 << shard,version << shard,results[i].includes(doc)]));
  });
  const groups = missing.map(()=>new Map());
  const costs = missing.map(()=>0);
  let count = 0;
  outer: for (let mask=0;mask<modeled;mask++) {
    for (let i=0;i<tested.length;i++) {
      const rows = tested[i];
      let n = 0;
      for (let j=0;j<rows.length;j++) {
        const row = rows[j];
        if ((mask & row[0]) !== row[1]) continue;
        if (!row[2]) continue outer;
        if (++n === 5) break;
      }
    }
    count++;
    if (count <= 16) {
      const stale = [];
      for (let j=0;j<shards;j++) if (mask & (1 << j)) stale.push(j);
      matches.push({stale});
    }
    missing.forEach((i,k)=>{
      const key = ranked(ranks[i],mask).join();
      const before = groups[k].get(key) || 0;
      groups[k].set(key,before + 1);
      costs[k] += before;
    });
  }
  const best = Math.min(...costs);
  const index = count === 1 && missing.length ? missing[0] :
    (best < count*(count-1)/2 ? missing[costs.indexOf(best)] : -1);
  return {count,matches,index,modeled,incomplete:count === 1 && missing.length > 0};
}
