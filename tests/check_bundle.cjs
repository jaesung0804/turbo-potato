// Exercise a real release's data layer and pure listing/ranking functions.
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),assert=require('node:assert/strict');
const {webcrypto}=require('node:crypto');
const site=path.resolve(process.argv[2]||'.work/site'),origin=process.argv[3];
const read=p=>fs.readFileSync(path.join(site,p),'utf8');
const context=vm.createContext({console,window:{addEventListener(){}},setTimeout,URL,URLSearchParams,Map,Set,Blob,Response,DecompressionStream,crypto:webcrypto,
 fetch:async (url,options)=>origin ? fetch(new URL(url,origin.endsWith('/')?origin:origin+'/'),{...options,signal:AbortSignal.timeout(45000)}) : new Response(fs.readFileSync(path.join(site,url)))});
vm.runInContext(read('result-pages.js')+'\n'+read('filter-select.js')+'\n'+read('data-store.js')+'\n'+read('app.js').replace(/init\(\)\.catch\([\s\S]*$/, ''),context);
const run=s=>vm.runInContext(s,context);
(async()=>{
 await run(`DashboardData.open().then(s=>{state.dataStore=s;state.summary=s.summary;state.recommendations=s.recommendations;
 state.recommendationByType=new Map(s.recommendations.recommendations.map(r=>[recommendationKey(r.region_code,r.building_key),r]));})`);
 const manifest=JSON.parse(read('data/dashboard_manifest.json'));
 const scored=run('state.recommendations.recommendations.filter(r=>r.valuation_comparison?.status==="available")');
 for(const rec of scored){
  context.rec=rec;
  assert.equal(run('reviewScoreAtPrice(rec,rec.valuation_comparison.comparison_price_billion)'),rec.valuation_comparison.score,
    'The displayed transaction price must reproduce the list score');
  assert.equal(run('reviewScoreAtPrice(rec,rec.valuation_comparison.neutral_price_billion)'),50,
    'Every displayed neutral price must produce exactly 50');
 }
 console.log(`Canonical price/score contract verified for ${scored.length} types.`);
 if(manifest.model.nowcast?.quantiles){
  const valued=run('state.recommendations.recommendations.filter(r=>r.current_valuation?.status==="available")');
  assert.equal(valued.length,manifest.model.nowcast.available_types);
  for(const rec of valued){
   context.rec=rec;
   const q=run('directPriceQuantiles(rec)');
   assert.ok(q,'Every available current price must carry ordered matching P10/P50/P90');
   assert.equal(q.prices_billion.p50,rec.current_valuation.price_billion);
   assert.equal(run('reviewScoreAtPrice(rec,rec.current_valuation.price_billion)'),50);
  }
  console.log(`Direct quantiles verified for ${valued.length} types.`);
 }
 if(manifest.monthly_results?.manual_snapshot==='2026-12-14'){
  context.snapshot=manifest;
  const audit=await run('DashboardData.compressed(snapshot.audit)');
  const receipt=JSON.parse(fs.readFileSync('metadata/followup_20261214.json','utf8'));
  const ledger=JSON.parse(fs.readFileSync('metadata/forward_ledger_20261214.json','utf8'));
  assert.equal(manifest.collection.sha256,ledger.source_sha256);
  assert.equal(manifest.model.recent_price_comparison.source_sha256,receipt.source_sha256);
  assert.equal(manifest.floor_predictions.sha256,ledger.floor_sha256);
  assert.equal(audit.followup.cohort,receipt.selection_sha256);
  assert.equal(audit.followup.tracking.length,8);
  assert.ok(audit.followup.tracking.every(t=>t.status==='not_mature'&&t.selected===100&&t.observed===0&&t.hit_pct===null));
  const rows=run('state.recommendations.recommendations');
  assert.equal(rows.length,audit.coverage.after.all.types);
  const chosen=scored.filter(r=>r.valuation_comparison.tracked_rank).sort((a,b)=>a.valuation_comparison.tracked_rank-b.valuation_comparison.tracked_rank);
  assert.equal(chosen.length,receipt.selection_size);
  assert.ok(chosen.every((r,i)=>r.valuation_comparison.tracked_rank===i+1&&
    r.current_valuation.recent_trade_count>=3&&r.recent_price_comparison.trade_count>=3));
  for(const [prefix,counts] of Object.entries(audit.coverage.after)){
   const matches=r=>prefix==='all'||r.region_code.startsWith(prefix);
   assert.equal(scored.filter(matches).length,counts.scored);
   if(prefix!=='all')assert.equal(chosen.filter(matches).length,receipt.region_counts[prefix]);
  }
  for(const {current_valuation:v} of rows){
   if(v.status!=='available')continue;
   const q=v.quantiles.prices_billion;
   assert.ok(Math.abs(v.uncertainty_ratio-(q.p90-q.p10)/q.p50)<1e-7);
  }
  const old=run("DashboardData.chooseSnapshot(snapshot,'?modelEdition=previous')");
  assert.equal(old.catalog.sha256,manifest.monthly_results.previous.catalog.sha256);
  assert.notEqual(old.catalog.sha256,manifest.catalog.sha256);
  assert.equal(old.floor_predictions,null);
  assert.equal(old.audit,null);
  const floors=await run('DashboardData.compressed(snapshot.floor_predictions)');
  assert.equal(floors.fields.join(','),'gu,key,floor,p10,p50,p90,n90');
  assert.equal(floors.rows.length,ledger.floor_keys);
  const totals={},keys=new Set();
  for(const [gu,key,floor,low,mid,high,n90] of floors.rows){
   assert.ok(Number.isInteger(floor)&&floor!==0&&low>0&&low<=mid&&mid<=high&&n90>=0);
   keys.add(gu+'|'+key+'|'+floor);
   totals[gu.slice(0,2)]=(totals[gu.slice(0,2)]||0)+1;
  }
  assert.equal(keys.size,ledger.floor_keys);
  for(const [prefix,n] of Object.entries(totals))assert.equal(n,ledger.regions[prefix].floors);
  assert.equal(Object.keys(totals).length,3);
  console.log('Manual release verified across three provinces, current and previous catalogs, frozen floors and selected types.');
 }
 if(manifest.model.nowcast?.price_confidence){
  const valued=run('state.recommendations.recommendations.filter(r=>r.current_valuation?.status==="available")');
  const counts={};
  for(const rec of valued){
   const v=rec.current_valuation,q=v.confidence;
   assert.equal(q.status,'available','Every currently calibrated price must expose its band');
   assert.match(q.grade,/^[ABCD]$/);
   assert.ok(q.lower_price_billion>0 && q.lower_price_billion<=v.price_billion && q.upper_price_billion>=v.price_billion);
   counts[q.grade]=(counts[q.grade]??0)+1;
   context.rec=rec;assert.equal(run('reviewScoreAtPrice(rec,rec.current_valuation.price_billion)'),50);
  }
  assert.deepEqual(counts,manifest.model.nowcast.price_confidence.current_grade_counts);
  console.log(`Price confidence bands verified for ${valued.length} types.`);
 }
 if(manifest.transaction_valuation){
  await run('state.dataStore.ensureTransactionValuations()');
  const replayed=run('state.recommendations.recommendations.filter(r=>r.transaction_valuation?.status==="available")');
  assert.ok(replayed.length>0,'The published contract replay cannot be empty');
  assert.ok(replayed.every(r=>Array.isArray(r.transaction_valuation.monthly)&&Array.isArray(r.transaction_valuation.recent_transactions)),
    'Every available contract summary must resolve to its lazy detail');
 }
 if(manifest.potential){
  context.potentialAsset=manifest.potential;
  const potential=await run('DashboardData.compressed(potentialAsset)');
  assert.equal(potential.rows.length,potential.cohort_size,'Potential cohort must be complete');
  assert.equal(new Set(potential.rows.map(r=>r.key)).size,potential.cohort_size,'Potential identities must be unique');
  assert.equal(Math.max(...potential.rows.map(r=>r.research_rank)),potential.cohort_size);
  if(manifest.potential_release){
   const g=potential.geography, rows=potential.rows;
   assert.equal(manifest.potential_release.sha256,manifest.potential.sha256);
   assert.equal(potential.cohort_size,10250);
   assert.equal(potential.hit_pct,null);
   assert.equal(potential.label_status,'not_mature');
   assert.equal(potential.new_cohort_observed_outcomes,0);
   assert.ok(rows.every((r,i)=>/^(11|41)\d{3}$/.test(r.gu)&&r.research_rank===i+1&&r.entry_n===r.n180&&r.entry_n>=3));
   assert.equal(new Set(rows.filter(r=>r.gu.startsWith('11')).map(r=>r.gu)).size,25);
   const gg=rows.filter(r=>r.gu.startsWith('41'));
   assert.equal(new Set(gg.map(r=>r.gu)).size,47);
   assert.deepEqual([...new Set(gg.map(r=>r.district.split(' ')[0]))].sort(),Object.keys(g.cities).sort());
   assert.equal(Object.keys(g.cities).length,31);
   assert.equal(rows.filter(r=>r.lag_sensitivity.both_top_decile).length,588);
   for(const city of ['가평군','연천군']){
    assert.equal(g.cities[city].observed,0);
    assert.equal(g.cities[city].hits,null);
   }
   context.editions=manifest;
   for(const [query,n] of [['?asof=published',2815],['?modelEdition=previous',3454]]){
    context.editionQuery=query;
    const archive=await run('DashboardData.compressed(DashboardData.chooseSnapshot(editions,editionQuery).potential)');
    assert.equal(archive.rows.length,n);
    assert.ok(archive.rows.every(r=>r.gu.startsWith('11')||r.gu==='41210'));
   }
  }
  console.log(`Separate potential cohort verified: ${potential.cohort_size} types.`);
 }
 await run('state.dataStore.ensureHistory()');
 context.latestPeriod=manifest.default_year;
 await run('state.dataStore.loadPeriod(latestPeriod)');
 run('state.year=latestPeriod;state.regionValueCache.clear();');
 assert.equal(run('typeItems().length'),manifest.model.valuation.recent_evidence_types,
   'The default view must include exactly the types with recent price and model evidence');
 assert.ok(run('typeItems().every(x=>{const r=aiRecommendationForItem(x);return r.current_valuation.recent_trade_count>=3&&r.recent_price_comparison.trade_count>=3;})'),
   'Default candidates must have at least three recent observations on both sides');
 run('state.recentEvidenceOnly=false;state.regionValueCache.clear();');
 for(const year of (origin?[manifest.default_year]:Object.keys(manifest.periods))){
  context.period=year;await run('state.dataStore.loadPeriod(period)');run('state.year=period;state.regionValueCache.clear();');
  for(const metric of ['price_billion','ai_score','yoy_rate']){
   context.metric=metric;run('state.metric=metric;state.regionValueCache.clear();');
   assert.equal(run('typeItems().length'),manifest.coverage[year].available_types,`Hidden results: ${year}/${metric}`);
   assert.equal(run('typeItems().reduce((s,x)=>s+x.building.count,0)'),manifest.coverage[year].represented_trades);
   assert.ok(run('groupedBuildings().length')>0);
  }
  run('aggregateRegionRates("gu",regionPeriodRate);aggregateRegionRates("dong",officialRegionAiScore);');
  console.log(`All ${year} results reachable: ${manifest.coverage[year].available_types} types / ${manifest.coverage[year].represented_trades} trades`);
 }
 run('state.search="";state.metric="price_billion";');
 const items=run('typeItems()');assert.ok(items.length);
 const comparisonYear=run('generatedYear()');
 const expectedUnion=items.filter(({region:r,building:b})=>['서울특별시','경기도'].includes(r.sido_name)
   && b.built_year && Math.max(0,comparisonYear-b.built_year)<=15);
 run('state.selectedSido=["서울특별시","경기도"];state.ageRange=["new","semi_new"];');
 assert.deepEqual(Array.from(run('typeItems().map(x=>x.region.code+"|"+x.building.key)')),
   expectedUnion.map(x=>x.region.code+'|'+x.building.key),'Combined filters must preserve the exact union across provinces and ages');
 run('globalThis.exportedRows=null;ResultPages.downloadCsv=(name,headers,rows)=>{exportedRows=rows;};exportResults();');
 assert.equal(run('exportedRows.length'),expectedUnion.length,'CSV must include every matching type, independent of pagination');
 assert.deepEqual(Array.from(run('exportedRows.map(r=>r[6])')),expectedUnion.map(x=>x.building.key));
 console.log(`Multi-select listing and CSV verified: ${expectedUnion.length} matching types.`);
 run('state.selectedSido=[];state.ageRange=[];');
 context.lastName=items.at(-1).building.building_name;
 assert.ok(run('state.search=lastName;typeItems().length')>0,'The final uncapped result must remain searchable');
 console.log(origin?'Public client data decoding and reachability verified.':'Real release data and ranking verification passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
