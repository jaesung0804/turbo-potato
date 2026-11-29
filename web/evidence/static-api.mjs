// No runtime API, source transactions, credentials, or database are used here.
export function createStaticAPI(fetcher=fetch,{onStats=()=>{}}={}) {
 let manifest=null;const catalogs=new Map(),details=new Map();let transferred=0,requests=0;
 const stats=()=>({requests,decoded_response_bytes:transferred,catalog_files:catalogs.size,catalog_area_rows:[...catalogs.values()].reduce((n,x)=>n+x.value.complexes.reduce((s,c)=>s+c.areas.length,0),0),catalog_retained_json_bytes:[...catalogs.values()].reduce((n,x)=>n+x.bytes,0),detail_files:details.size,detail_retained_json_bytes:[...details.values()].reduce((n,x)=>n+x.bytes,0)});
 const emit=()=>onStats(stats());
 const abort=signal=>{if(signal?.aborted)throw new DOMException('Aborted','AbortError');};
 async function read(path,meta,signal){
  abort(signal);let response;try{response=await fetcher(path,{signal,cache:path==='manifest.json'?'no-store':'force-cache'});}catch(e){if(e.name==='AbortError')throw e;throw Error('정적 자료를 읽지 못했습니다. 연결을 확인하고 다시 시도하세요.');}
  if(!response.ok)throw Error('정적 자료 읽기 실패 ('+response.status+'). 다시 시도하세요.');
  const bytes=new Uint8Array(await response.arrayBuffer());abort(signal);transferred+=bytes.length;requests++;
  if(meta){const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(v=>v.toString(16).padStart(2,'0')).join('');if(bytes.length!==meta.bytes||digest!==meta.sha256)throw Error('자료 해시가 일치하지 않습니다. 새로고침 후 다시 확인하세요.');}
  const value=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
  if(manifest && value.version!==manifest.version)throw Error('목록과 상세 자료 버전이 다릅니다. 새로고침하세요.');emit();return {value,bytes:bytes.length};
 }
 async function init(signal){if(!manifest){const x=await read('manifest.json',null,signal);if(x.value.schema_version!==1)throw Error('지원하지 않는 자료 형식입니다.');manifest=x.value;}return manifest;}
 async function loadCatalog(region,signal){
  await init(signal);const regs=region==='all'?Object.keys(manifest.catalogs):[region];const metas=regs.flatMap(r=>manifest.catalogs[r]||[]);
  for(let i=0;i<metas.length;i+=3){await Promise.all(metas.slice(i,i+3).map(async m=>{if(!catalogs.has(m.path)){const x=await read(m.path,m,signal);abort(signal);catalogs.set(m.path,x);emit();}}));}
  return metas.flatMap(m=>catalogs.get(m.path).value.complexes);
 }
 function validate(p){
  const region=p.region||'all',scope=p.scope||'all',q=(p.q||'').trim();if(!['all','Seoul','Gyeonggi','Incheon'].includes(region)||!['all','budget1608','policy','excluded'].includes(scope))throw Error('지역 또는 조회 범위를 확인하세요.');
  if(q.length>80)throw Error('검색어는 80자 이내로 입력하세요.');const bounds=['min','max'].map(k=>{const s=p[k]??'';if(s==='')return null;if(!/^\+?(?:\d+(?:\.\d*)?|\.\d+)$/.test(s))throw Error('가격은 억원 단위 숫자로 입력하세요.');const n=Number(s);if(!Number.isFinite(n)||n<0||n>10000)throw Error('가격 범위를 확인하세요.');return n;});
  if(bounds.every(v=>v!==null)&&bounds[0]>bounds[1])throw Error('최소 가격이 최대 가격보다 큽니다.');return {region,scope,q,bounds};
 }
 function selectedArea(a,f){const price=f.scope==='budget1608'?a[7]:a[2];return !(f.scope==='budget1608'&&a[4]===null)&&!(f.scope==='policy'&&!(a[5]&1))&&!(f.scope==='excluded'&&(a[5]&1))&&!(f.bounds[0]!==null&&(price===null||price<f.bounds[0]))&&!(f.bounds[1]!==null&&(price===null||price>f.bounds[1]));}
 async function filtered(p,signal){const f=validate(p),cs=await loadCatalog(f.region,signal);abort(signal);return {f,rows:cs.filter(c=>`${c.district} ${c.dong} ${c.parcel||''} ${c.name}`.includes(f.q)).map(c=>({...c,areas:c.areas.filter(a=>selectedArea(a,f))})).filter(c=>c.areas.length)};}
 const compare=(a,b)=>a<b?-1:a>b?1:0;
 async function locate(key,signal,region='all'){if(!/^[a-f0-9]{64}$/.test(key||''))throw Error('유효한 면적 그룹을 선택하세요.');let cs=[...catalogs.values()].flatMap(x=>x.value.complexes);let result;const find=()=>{for(const c of cs){const a=c.areas.find(a=>a[0]===key);if(a)return {c,a};}return null;};result=find();if(!result){cs=await loadCatalog(region,signal);result=find();}if(!result)throw Error('10월 6일 기준 저장 근거에서 해당 주소와 면적을 찾을 수 없습니다.');return result;}
 async function detail(cid,signal){const prefix=cid.slice(0,2);let x=details.get(prefix);if(x){details.delete(prefix);details.set(prefix,x);return x.value.complexes[cid];}const m=manifest.details[prefix];if(!m)throw Error('단지 상세 위치가 없습니다.');x=await read(m.path,m,signal);abort(signal);details.set(prefix,x);while(details.size>4)details.delete(details.keys().next().value);emit();const c=x.value.complexes[cid];if(!c)throw Error('단지 상세 식별자가 일치하지 않습니다.');return c;}
 async function api(path,p={},signal){
  const began=performance.now();await init(signal);abort(signal);
  if(p.version&&p.version!==manifest.version)throw Error('자료 버전이 바뀌었습니다. 새로고침하세요.');let out;
  if(path==='/api/summary')out=(await read(manifest.summary.path,manifest.summary,signal)).value;
  else if(path==='/api/research')out=(await read(manifest.research.path,manifest.research,signal)).value;
  else if(path==='/api/search'){
   const {f,rows}=await filtered(p,signal);const offset=Number(p.offset||0);if(!Number.isSafeInteger(offset)||offset<0||offset>57444)throw Error('페이지 범위를 확인하세요.');
   const counts={areas:0,complexes:rows.length,model_policy:0,school:0,station:0,station_conflict:0,address_unresolved:0,price_missing:0};
   for(const c of rows)for(const a of c.areas){counts.areas++;['model_policy','school','station','station_conflict','address_unresolved'].forEach((k,i)=>counts[k]+=Number(Boolean(a[5]&(1<<i))));counts.price_missing+=Number((f.scope==='budget1608'?a[3]:a[2])===null);}
   const rank=c=>Math.min(...c.areas.map(a=>a[4]??Infinity));rows.sort((a,b)=>f.scope==='budget1608'?rank(a)-rank(b)||compare(a.cid,b.cid):compare(a.district,b.district)||compare(a.dong,b.dong)||compare(a.name,b.name)||compare(a.cid,b.cid));
   out={filtered:counts,complexes:rows.slice(offset,offset+30).map(c=>({cid:c.cid,district:c.district,dong:c.dong,name:c.name,parcel:c.parcel,area_count:c.areas.length,first_budget_rank:rank(c)})),offset,next_offset:offset+30<rows.length?offset+30:null};
  }else if(path==='/api/areas'){
   const {f,rows}=await filtered(p,signal);out={areas:rows.filter(c=>c.cid===p.cid).flatMap(c=>c.areas.map(a=>({id:a[0],cid:c.cid,area:a[1],display_price:f.scope==='budget1608'?a[3]:a[2],budget_rank:a[4]}))).sort((a,b)=>Number(a.area)-Number(b.area)||compare(a.area,b.area)||compare(a.id,b.id))};
  }else if(path==='/api/lookup'){const {c,a}=await locate(p.key,signal,p.region||'all');out={row:{...c,areas:undefined,id:a[0],area:a[1],budget_rank:a[4]}};}
  else if(path==='/api/context'){
   if(p.reference_date!==manifest.history_window[1])throw Error('정적 요약은 2026-10-06 기준만 제공합니다. 임의 기준일 조회는 로컬 원자료 API가 필요합니다.');
   if(!['baseline','read_error'].includes(p.scenario||'baseline'))throw Error('조회 상태를 확인하세요.');
   if(p.scenario==='read_error')throw Error('격리 검증 fixture: 읽기 실패. 실제 수집 실패를 뜻하지 않습니다.');
   const raw=String(p.floor??'');if(raw!==''&&!/^-?\d{1,8}$/.test(raw))throw Error('층은 부호를 포함한 8자리 이내 정수로 입력하세요.');const floor=raw===''?null:Number(raw);
   const {c}=await locate(p.key,signal),d=await detail(c.cid,signal),a=d.areas[p.key];if(!a)throw Error('목록과 상세 면적이 일치하지 않습니다.');
   const values=floor===null?null:a.floor_summaries[String(floor)]||[0,0,0,0,null,null,null];let h={status:'floor_required',rows:[],observed_rows:null,noncancelled_rows:null};
   if(values){h={...h,...Object.fromEntries(manifest.floor_summary_columns.map((k,i)=>[k,values[i]])),noncancelled_rows:values[0]-values[1],status:values[0]?'observed_exact_floor_rows':'no_observed_exact_floor_rows',window_start:manifest.history_window[0],window_end:manifest.history_window[1],full_180day_source_window:true};}
   out={candidate:a.candidate,navigation_region:c.region,snapshot_history:a.snapshot_history,history:h,amenity:a.amenity_override||d.amenity,clocks:{...manifest.clocks,requested_contract_reference_date:p.reference_date},request_echo:{key:p.key,floor,reference_date:p.reference_date,scenario:p.scenario||'baseline'},static_history_summary:true};
  }else throw Error('지원하지 않는 정적 조회입니다.');
  abort(signal);emit();onStats({...stats(),last_operation:path,last_operation_ms:performance.now()-began});return {...out,version:manifest.version};
 }
 return {api,init,stats};
}
