import {createStaticAPI} from './static-api.mjs';
import {createFlow,validateSelection} from './flow.mjs';
const $=id=>document.getElementById(id),ui={search:$('search'),complex:$('complex'),area:$('area'),floor:$('floor'),date:$('reference-date'),scenario:$('scenario'),query:$('query'),result:$('result'),status:$('status'),error:$('error')};
const el=(tag,text='',cls='')=>{const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;};
const n=x=>x==null?'미확인':Number(x).toLocaleString('ko-KR'),money=x=>x==null?'미확인':Number(x).toFixed(2)+'억원',metres=x=>x==null?'미확인':Math.round(x).toLocaleString('ko-KR')+'m';
const card=title=>{const e=el('section','','card');e.append(el('h3',title));return e;},line=(e,t,cls='')=>e.append(el('p',t,cls));
let version='',offset=0,nextOffset=null,listToken=0,areaToken=0,navigationToken=0,activeList=null,activeArea=null;
const regions={Seoul:'서울',Gyeonggi:'경기',Incheon:'인천'};
const filters=()=>({region:$('region').value,scope:$('scope').value,q:ui.search.value.trim(),min:$('min-price').value.trim(),max:$('max-price').value.trim()});
function selection(){const raw=ui.floor.value.trim();return {key:ui.area.value||null,floor:raw===''?null:(/^-?\d+$/.test(raw)?Number(raw):NaN),reference_date:ui.date.value,scenario:ui.scenario.value};}
const backend=createStaticAPI(fetch,{onStats:s=>{if(new URLSearchParams(location.search).get('qa')==='1'){$('qa').hidden=false;$('qa-data').textContent=JSON.stringify({...s,js_heap_used_bytes:performance.memory?.usedJSHeapSize??null,js_heap_limit_bytes:performance.memory?.jsHeapSizeLimit??null});}}});
async function api(path,params={},signal){return backend.api(path,{version,...params},signal);}

function display(q){
 const c=q.candidate,s=q.snapshot_history,h=q.history,a=q.amenity,b=c.original_budget_candidate;
 const intro=card(`${c.name} · ${c.area}㎡`);intro.dataset.candidateKey=c.key;
 line(intro,`${c.district} ${c.dong} ${c.parcel||'지번 미확인'}`);line(intro,`최종 관측일 비취소 중위가격 ${money(c.latest_day_median_oku)} · ${c.latest_noncancelled_date||'해당 관측 없음'}`);
 line(intro,c.model_policy_eligible?'기존 모델 정책 집합에 포함 · 실제 예측 존재/주소 연결 완료와는 별개':'기존 모델 정책에서 제외 · 원천 이력은 유지','badge');
 if(b){line(intro,`원래 전체 순위 #${b.research_rank} / 예산 내 #${b.budget_rank} · 당시 180일 대표가격 ${money(b.entry_reference_oku)}`);line(intro,`연구 신호 ${Number(b.predicted_relative_change_pct).toFixed(2)}% · 24개월 상대상승 연구점수이며 확률·실현수익률이 아닙니다.`);line(intro,`후보 origin ${b.forecast_origin} / 피처 cutoff ${b.feature_cutoff} / 생성 ${b.forecast_created_at_utc}`,'muted');}
 line(intro,'표시 가격은 저장 거래에서 계산한 값입니다. 현재 매물호가·현재 모델 추정가격·실거주 적합성을 뜻하지 않습니다.','hint');
 const address=CandidateLinks.normalize({region:q.navigation_region,district_name:c.district,dong:c.dong,complex:c.name,parcel:c.parcel,area:c.area});
 const go=el('a',CandidateLinks.exact(address)?'이 평형의 최근 신고 실거래':'시군구를 선택해 최근 신고 조회');
 go.href=CandidateLinks.href('trades',address,{floor:q.request_echo.floor});intro.append(go);
 const history=card('거래 이력 · 원천 연결과 관측 없음 구분');
 line(history,'정적 요약: 2026-04-10 ~ 2026-10-06의 동일 면적·동일 층 집계입니다. 개별 거래행·임의 기준일 조회는 이 화면에 포함되지 않습니다.','hint');
 line(history,`이 면적의 원천 행 ${n(s.raw_rows)} · 취소 표시 ${n(s.cancelled_marked_rows)} · 비취소 스냅샷 행 ${n(s.noncancelled_snapshot_rows)}`);
 line(history,`보유 계약일 ${s.first_contract_date} ~ ${s.latest_contract_date} · 소스 주소 상태 ${s.source_identity_level==='valid_source_address_identity'?'주소 키 구성 가능':'지번 미확정 관측 그룹'}`,'muted');
 line(history,`가상 입력 ${q.request_echo.floor===null?'층 미입력':q.request_echo.floor+'층'} / 기준일 ${q.request_echo.reference_date}`);
 const statuses={floor_required:'층 미입력: 동일 층 관측 여부는 미확인입니다.',outside_registered_source:'기준일이 보유 자료 범위 밖입니다. 거래 0건으로 해석하지 마세요.',partial_source_window:'최근 180일 창 중 일부만 보유합니다. 전체 기간 거래수는 미확인입니다.',no_observed_exact_floor_rows:'보유 창에서 동일 면적·동일 층 관측 행이 없습니다. 실제 시장에 거래가 없었다는 뜻은 아닙니다.',observed_exact_floor_rows:'동일 면적·동일 층의 저장 관측입니다. 실제 매물호가가 아닙니다.'};line(history,statuses[h.status]||'조회 근거 미확인','hint');
 if(h.observed_rows!==null){line(history,`관측 ${n(h.observed_rows)}행 / 비취소 ${n(h.noncancelled_rows)}행 / 취소 표시 ${n(h.cancelled_rows)}행 · 동일 내용 중복 ${n(h.duplicate_excess_retained)}행 유지`);line(history,`비취소 관측 가격 범위 ${money(h.min_price)} ~ ${money(h.max_price)} · 최근 관측 ${h.latest_date||'없음'}`);}
 if(h.rows.length){const wrapper=el('div','','trade-table-scroll');wrapper.tabIndex=0;wrapper.setAttribute('role','region');wrapper.setAttribute('aria-label','동일 면적 동일 층 거래 이력 표');const t=el('table'),head=el('tr'),body=el('tbody');for(const x of ['계약일','층','가격','취소 표시','원천 행']){const th=el('th',x);th.scope='col';head.append(th);}t.append(head,body);for(const r of h.rows){const tr=el('tr');for(const x of [r.day,r.floor,money(r.price),r.cancelled?'있음 '+(r.cancellation_day||'일자 미상'):'없음 · 미정정 보장 아님',r.source_row])tr.append(el('td',String(x)));body.append(tr);}wrapper.append(t);history.append(wrapper);line(history,'최근 최대 50행 표시. 동일일 복수 거래와 중복 행은 보존합니다.','muted');}
 line(history,'취소 여부는 보유 스냅샷의 표시입니다. 정정·전체 취소 이력과 과거 공개시각은 미확인입니다. 기준일 이후 계약은 제외합니다.','muted');
 const location=el('div','','grid'),school=card('학교 · 참고 직선거리'),station=card('역 · 참고 직선거리');
 const level={original_exact_address:'기존 정확 주소',official_reb_alias_same_parcel:'공식 별칭 + 동일 지번',official_admin_code_same_building_parcel:'공식 법정동 변경 + 동일 건물·지번',unresolved:'주소 연결 미확인'};
 line(school,level[a.match_level]||'연결 미확인','badge');
 if(a.school_distance_m!==null){line(school,(a.schools||[]).map(s=>s.name).join(' / '));line(school,`${metres(a.school_distance_m)} · 좌표 기준 참고값`);}else line(school,'주소·단지 연결 근거가 부족해 학교 이름과 거리를 제공하지 않습니다. 학교가 없다는 의미가 아닙니다.');
 line(school,'최근접 초등학교 참고자료 · 배정학교/보행경로 미확인 · 학교 자료 기준 2026-03-20','hint');
 if(a.station_distance_m!==null){line(station,(a.stations||[]).map(s=>`${s.name} (${s.line})`).join(' / '));line(station,`${metres(a.station_distance_m)} · TAIMS 784개 기준점 집합 내 최근접`);}else line(station,a.conflict_evidence?.length?'출처 간 역 좌표 충돌: 제공 거리 보류. 103개 면적 그룹에 해당합니다.':'주소 연결 또는 역 참고 근거 미확인. 역이 없다는 의미가 아닙니다.');
 line(station,'현재 전체 철도망·운영 여부·출입구·실제 보행은 미확인입니다.','hint');
 if(a.kapt_reported_category){line(station,`별도 KAPT 신고 시간 범주: ${a.kapt_reported_category.raw_text||JSON.stringify(a.kapt_reported_category)} · 거리로 환산하지 않음`,'muted');}
 location.append(school,station);const provenance=card('자료 시점과 연결 근거');line(provenance,`거래 계약일 최대 ${q.clocks.source_contract_max} / 생활입지 관측 ${q.clocks.amenity_observed_at} / 통합 생성 UTC ${q.clocks.assembled_at_utc}`);line(provenance,'위경도 자료라는 설명은 확인했지만 CRS와 각 좌표 유효시점은 미확인입니다. 계산 참고값이며 검증 완료 거리로 승격하지 않았습니다. 과거 학습 시점 사용은 차단 상태입니다.','hint');
 const missingReasons={address_present_but_name_not_exact:'주소는 있으나 단지 명칭을 연결할 공식 근거가 부족합니다.',name_present_but_address_or_parcel_not_exact:'이름은 있으나 동 또는 지번이 일치하지 않습니다.',no_name_or_dong_parcel_match_in_master_district:'해당 지역 기준자료에서 이름·동지번 일치를 찾지 못했습니다.',district_code_absent_from_master_reference:'행정구역 코드 변경 관계가 아직 확인되지 않았습니다.',multiple_master_ids_at_same_source_identity:'같은 원천 식별자에 여러 단지 ID가 있어 확정하지 않았습니다.',source_parcel_non_numeric_unresolved:'블록·지번 표기가 미확정이라 주소를 확정하지 않았습니다.'};
 if(a.remaining_reason)line(provenance,'남은 연결 사유: '+(missingReasons[a.remaining_reason]||'추가 주소 근거가 필요합니다.'));const details=el('details');details.append(el('summary','선택 행의 출처 식별 근거'));const pre=el('pre',JSON.stringify({source_area_group_id:c.key,match:a.match_level,evidence:a.identity_evidence,station_conflict:a.conflict_evidence},null,2));details.append(pre);provenance.append(details);
 ui.result.append(intro,history,location,provenance);
}
const flow=createFlow(async(s,signal)=>api('/api/context',{...s,floor:s.floor===null?'':String(s.floor)},signal),state=>{
 ui.result.replaceChildren();ui.result.hidden=true;ui.error.hidden=!state.error;ui.error.textContent=state.error||'';
 ui.status.textContent=state.loading?'선택한 후보 근거 확인 중 · 이전 결과는 지웠습니다.':state.error?'조회 실패 · 이전 결과를 표시하지 않습니다.':state.result?'선택한 면적·층·기준일의 저장 근거입니다.':'선택과 입력을 확인한 뒤 근거를 조회하세요.';ui.query.textContent=state.loading?'조회 중…':'근거 조회';
 for(const field of [ui.area,ui.floor,ui.date])field.removeAttribute('aria-invalid');if(state.errorField&&ui[state.errorField])ui[state.errorField].setAttribute('aria-invalid','true');
 if(state.result){display(state.result);ui.result.hidden=false;}
});
const invalidate=()=>flow.invalidate(selection());
function resetArea(){areaToken++;activeArea?.abort();ui.area.replaceChildren(new Option('정확 면적을 선택하세요',''));ui.area.disabled=true;ui.query.disabled=true;ui.floor.value='';invalidate();}
let back=null;
function currentHash(){return '#'+new URLSearchParams({...filters(),...(back?{return:back}:{}),offset:String(offset),key:ui.area.value||'',floor:ui.floor.value,date:ui.date.value,scenario:ui.scenario.value}).toString();}
function push(){const hash=currentHash();if(location.hash!==hash)history.pushState(null,'',hash);}
async function loadList({pushURL=false,keepOffset=false}={}){
 const token=++listToken;activeList?.abort();activeList=new AbortController();if(!keepOffset)offset=0;resetArea();ui.complex.replaceChildren(new Option('단지를 선택하세요',''));ui.complex.disabled=true;$('filter-error').hidden=true;$('prev').disabled=$('next').disabled=true;
 $('price-help').textContent=$('scope').value==='budget1608'?'가격 필터: 기존 2026-08-31 기준 180일 대표가격. 기존 예산 내 순위 값을 그대로 표시합니다.':'가격 필터: 각 면적의 최종 관측일 비취소 중위가격. 가격 결측은 가격 조건이 있을 때만 제외합니다.';
 $('search-count').textContent='필터 목록 확인 중…';
 try{const data=await api('/api/search',{...filters(),offset:String(offset)},activeList.signal);if(token!==listToken)return null;
  for(const c of data.complexes)ui.complex.append(new Option(`${c.name} · ${c.district} ${c.dong} ${c.parcel||'지번 미확인'} · ${c.area_count}개 면적`,c.cid));ui.complex.disabled=!data.complexes.length;nextOffset=data.next_offset;
  $('search-count').textContent=`현재 필터 ${n(data.filtered.complexes)}개 단지 그룹 / ${n(data.filtered.areas)}개 면적 · 모델 정책 포함 ${n(data.filtered.model_policy)} · 주소 미확인 ${n(data.filtered.address_unresolved)} · 학교 ${n(data.filtered.school)} · 역 참고 ${n(data.filtered.station)} · 역 충돌 ${n(data.filtered.station_conflict)} · 가격 결측 ${n(data.filtered.price_missing||0)}${data.complexes.length?'':' · 검색 결과 없음'}`;
  $('prev').disabled=!offset;$('next').disabled=nextOffset===null;$('page-label').textContent=`${Math.floor(offset/30)+1}페이지 · 단지 최대 30개씩`;
  if(pushURL)push();return data;
 }catch(e){if(token!==listToken||e.name==='AbortError')return null;$('filter-error').hidden=false;$('filter-error').textContent=e.message;$('search-count').textContent='목록 읽기 실패 · 이전 후보와 근거를 지웠습니다.';return null;}
}
async function loadAreas(){const cid=ui.complex.value;resetArea();if(!cid)return;const token=++areaToken;activeArea=new AbortController();try{const data=await api('/api/areas',{...filters(),cid},activeArea.signal);if(token!==areaToken)return;for(const r of data.areas)ui.area.append(new Option(`${r.area}㎡ · ${money(r.display_price)}${r.budget_rank?' · 예산 내 #'+r.budget_rank:''}`,r.id));ui.area.disabled=!data.areas.length;}catch(e){if(e.name==='AbortError'||token!==areaToken)return;ui.error.hidden=false;ui.error.textContent=e.message;}}
ui.complex.addEventListener('change',()=>{navigationToken++;loadAreas();});ui.area.addEventListener('change',()=>{navigationToken++;ui.floor.value='';ui.query.disabled=!ui.area.value;invalidate();});for(const f of [ui.floor,ui.date])f.addEventListener('input',()=>{navigationToken++;invalidate();});ui.scenario.addEventListener('change',()=>{navigationToken++;invalidate();});
$('filters').addEventListener('submit',e=>{e.preventDefault();navigationToken++;loadList({pushURL:true});});for(const name of ['scope','region'])$(name).addEventListener('change',()=>{navigationToken++;loadList({pushURL:true});});
// Editing a pending filter invalidates the selected detail immediately, before submission.
for(const f of [ui.search,$('min-price'),$('max-price')])f.addEventListener('input',()=>{navigationToken++;listToken++;activeList?.abort();resetArea();ui.complex.disabled=true;$('prev').disabled=$('next').disabled=true;$('search-count').textContent='조건 변경 · 목록 조회를 눌러 적용하세요.';});
$('prev').addEventListener('click',()=>{navigationToken++;offset=Math.max(0,offset-30);loadList({pushURL:true,keepOffset:true});});$('next').addEventListener('click',()=>{navigationToken++;if(nextOffset!==null){offset=nextOffset;loadList({pushURL:true,keepOffset:true});}});
ui.query.addEventListener('click',()=>{navigationToken++;if(!validateSelection(selection()))push();flow.request();});
async function restore(){const token=++navigationToken,p=new URLSearchParams(location.hash.slice(1));for(const name of ['region','scope'])$(name).value=p.get(name)||'all';ui.search.value=p.get('q')||'';$('min-price').value=p.get('min')||'';$('max-price').value=p.get('max')||'';offset=/^\d+$/.test(p.get('offset')||'')?Number(p.get('offset')):0;back=CandidateLinks.safeReturn(p.get('return'))?p.get('return'):null;CandidateLinks.setReturn($('return-selection'),back);
 const linked=['complex','parcel','area','district','district_name','scopeOnly'].some(k=>p.has(k));
 const unit=CandidateLinks.normalize(Object.fromEntries(p));
 let key=p.get('key');
 if(linked && !ui.search.value) ui.search.value=(unit.district_name+' '+unit.dong).trim();
 const data=await loadList({keepOffset:true});if(token!==navigationToken||!data)return;
 if(linked){
   if(p.has('scopeOnly') || !CandidateLinks.exact(unit) || !unit.district){
     ui.error.hidden=false;ui.error.textContent='주소와 면적을 확정하지 못했습니다. 시군구·법정동으로 검색한 뒤 단지와 면적을 선택하세요.';return;
   }
   key=await CandidateLinks.areaKey(unit);if(token!==navigationToken)return;
 }
 if(!key)return;
 try{const selected=await api('/api/lookup',{key,region:linked?unit.region:'all'});if(token!==navigationToken)return;const r=selected.row;
 if(linked && (r.region!==unit.region || CandidateLinks.clean(r.dong)!==unit.dong || CandidateLinks.clean(r.name)!==unit.complex ||
     CandidateLinks.parcel(r.parcel)!==unit.parcel || CandidateLinks.area(r.area)!==unit.area ||
     (unit.district_name && CandidateLinks.clean(r.district)!==unit.district_name))) throw Error('같은 주소와 면적의 저장 근거를 확인하지 못했습니다.');
 if(![...ui.complex.options].some(o=>o.value===r.cid)){ui.complex.append(new Option(`${r.name} · ${r.district} ${r.dong} · 이력에서 복원`,r.cid));ui.complex.disabled=false;}ui.complex.value=r.cid;await loadAreas();if(token!==navigationToken)return;if(![...ui.area.options].some(o=>o.value===key))throw Error('저장된 선택이 현재 필터에 포함되지 않습니다.');ui.area.value=key;ui.query.disabled=false;ui.floor.value=p.get('floor')||'';ui.date.value=p.get('date')||'2026-10-06';ui.scenario.value=p.get('scenario')||'baseline';invalidate();flow.request();}catch(e){if(token!==navigationToken)return;resetArea();ui.error.hidden=false;ui.error.textContent=e.message;}}
window.addEventListener('popstate',restore);
function renderResearch(payload){
 const root=$('research'),r=payload.research;if(!r){root.textContent=payload.message||'검증된 연구 자료 수신 대기';return;}root.replaceChildren();
 line(root,'완료된 연구 비교 · 지역 통합 10 fit + 이력 4특징 6 fit · 미채택 · 운영 모델 교체 없음','badge warn');
 line(root,'F0는 이번 지역별 32특징 연구 기준선입니다. 홈페이지 운영 모델과 동일하다고 확인되지 않았습니다. 2025는 재사용 개발 자료, 2026은 재사용 진단 자료이며 독립 검증이 아닙니다.','hint');
 line(root,'가격대는 동일 F0의 예측가격 [6억,9억), [9억,12억)으로 고정했습니다. 실제 정답이나 후보 모델 값으로 구간을 바꾸지 않았습니다. MAE 변화율은 음수일 때 개선이고, MAPE 차이는 %p입니다.','muted');
 line(root,'서울·경기·인천 통합은 서울 2026 전체 MAE가 1.932% 낮아져도 관심 가격대가 10.910% / 16.972% 악화되어 채택하지 않았습니다.');
 line(root,'이력 4특징은 개선 후보지만 희소·미관측 단지에서 악화가 있습니다. 조건부 적용은 실패 구간을 본 뒤 만든 개발 가설입니다. 일부 신뢰구간은 0을 포함하며 독립 확인이 필요합니다.');
 function table(parent,headers,rows){const scroll=el('div','','trade-table-scroll');scroll.tabIndex=0;scroll.setAttribute('role','region');scroll.setAttribute('aria-label','모델 연구 수치 비교 표');const t=el('table'),head=el('tr');for(const name of headers){const th=el('th',name);th.scope='col';head.append(th);}t.append(head);for(const row of rows){const tr=el('tr');for(const x of row)tr.append(el('td',String(x)));t.append(tr);}scroll.append(t);parent.append(scroll);}
 const f3=x=>Number(x).toFixed(3),f4=x=>Number(x).toFixed(4);
 for(const fold of ['dev2025','diag2026']){const det=el('details');det.append(el('summary',fold==='dev2025'?'2025 재사용 개발 비교':'2026 재사용 진단 비교'));const p=r.periods[fold];line(det,`학습 ${p.train.join(' ~ ')} / 평가 ${p.eval.join(' ~ ')} · anchor 누락 제외 ${p.excluded_eval_anchor_missing}행`);
  table(det,['지역','학습 n','평가 전체 n','F0 6~9억 n','F0 9~12억 n','F0 MAE 전체/6~9/9~12 (만원)','F0 MAPE 전체/6~9/9~12 (%)'],Object.keys(r.definitions.regions).map(reg=>[r.definitions.regions[reg],p.train_n[reg],...p.eval_n_all_6to9_9to12[reg],r.F0_baseline_metrics[fold][reg].mae_manwon.map(x=>x.toFixed(2)).join(' / '),r.F0_baseline_metrics[fold][reg].mape_pct.map(f4).join(' / ')]));
  const rows=[];for(const [pool,byreg] of Object.entries(r.regional_pooling.results[fold]))for(const [reg,m]of Object.entries(byreg))rows.push([pool==='SG'?'서울+경기':'서울+경기+인천',r.definitions.regions[reg],...m.mae_change_pct.map(f3),m.mape_delta_pp.map(f4).join(' / ')]);
  for(const [arm,label] of [['regional_plus4','지역별 + 이력 4특징'],['single_condition','추가 이력 조건 적용']])for(const [reg,m]of Object.entries(r[arm].results[fold]))rows.push([label,r.definitions.regions[reg],...m.mae_change_pct.map(f3),m.mape_delta_pp.map(f4).join(' / ')]);
  table(det,['비교 후보','지역','전체 MAE 변화 %','6~9억 MAE 변화 %','9~12억 MAE 변화 %','MAPE 차이 전체/6~9/9~12 (%p)'],rows);
  table(det,['조건부 적용 지역','F1 행','F0 유지 행'],Object.entries(r.single_condition.branches[fold]).map(([reg,v])=>[r.definitions.regions[reg],...v]));root.append(det);
 }
 const risk=el('details');risk.append(el('summary','악화 구간과 불확실성'));table(risk,['분할','지역','구간','n','항상 4특징 적용 MAE 변화 %'],r.risk_groups.always_plus4_rows.map(row=>[row[0],r.definitions.regions[row[1]],row[2],row[3],f3(row[4])]));line(risk,`서울 2026 단지 동일가중 MAE 차이 +${r.risk_groups.Seoul2026_plus4_equal_complex_MAE_delta_manwon.toFixed(2)}만원.`);
 table(risk,['지역','2025 조건부 vs 항상4특징 전체 MAE 변화 %','2026 미관측 단지 조건부 vs F0 MAE 변화 %'],['S','G','I'].map(reg=>[r.definitions.regions[reg],f3(r.risk_groups.gate_vs_always_plus4_2025_overall_MAE_change_pct[reg]),f3(r.risk_groups.gate2026_unseen_complex_MAE_change_pct[reg])]));line(risk,'2026 서울 전체·세 지역 미관측 단지·인천 9~12억(n=141)의 이득은 불확실합니다. 시간 충격을 포괄한 보장이나 독립 검증이 아닙니다.');root.append(risk);
 line(root,'검증된 추가 이력 >0이면 F1, 검증된 0건이면 F0 유지라는 조건 1개를 검토했습니다. 주소·원천·이력 미확인은 pending이며 0으로 채우지 않습니다. 0건 구간의 차이 0은 구조상 동일 예측을 쓴 결과입니다.','hint');
 line(root,'전체 미래 예측은 생성하지 않았습니다. 전체 32특징·anchor 입력 재구성은 미완료이며 후보 P10/P90도 없습니다. 이번 학교·역 연결을 위 과거 모델 학습에 사용하지 않았습니다.','hint');
 line(root,`연구 결과 기준 UTC ${r.as_of_utc} · cloud 원본 수치 182개 대조 보고를 보존했습니다. PC는 별도 실제 원천·75열·순서·집계를 검증했으며 cloud 학습 결과 파일을 재검산한 것은 아닙니다.`,'muted');
 const v=payload.pc_integration_verification;if(v)line(root,`PC 실제 파일: ${n(v.PC_actual_csv_rows)}행 / ${v.PC_actual_csv_columns}열 · 양방향 키 비일대일 ${v.PC_to_cloud_nonunique}/${v.cloud_to_PC_nonunique} · 좌표 CRS는 여전히 미확인.`,'muted');
}
async function init(){
 const data=await backend.api('/api/summary');version=data.version;const s=data.summary,box=$('global-summary');box.replaceChildren();
 line(box,`원천 전체 ${n(s.all_area_groups)}개 면적 / ${n(s.all_complex_groups)}개 단지 그룹 · 기존 모델 정책 ${n(s.model_policy_area_groups)}개 / 제외 ${n(s.excluded_policy_area_groups)}개`);
 line(box,'정책 제외 2,050개 = 취소 표시만 있는 93개 + 비취소가 모두 직거래인 1,957개. 모델 정책 분모와 주소 연결 성공 여부는 별개입니다.','muted');
 line(box,`거래 원천 ${n(s.raw_history_rows)}행 · 계약일 최대 ${s.source_cutoff} · 생활입지 관측 ${s.amenity_observed_date} · 생성 UTC ${s.generated_at_utc}`,'muted');
 const t=el('table'),h=el('tr');for(const x of ['지역','전체 면적','정책 포함','정책 제외','학교','역 참고','역 충돌','주소 미확인'])h.append(el('th',x));t.append(h);for(const [region,r]of Object.entries(s.region_counts)){const tr=el('tr');for(const v of [regions[region],r.all,r.model_policy,r.excluded_policy,r.school,r.station,r.station_conflict,r.address_unresolved])tr.append(el('td',typeof v==='number'?n(v):v));t.append(tr);}$('region-summary').replaceChildren(t);
 if(location.hash)await restore();else {$('search-count').textContent='지역과 조건을 선택한 뒤 목록 조회를 누르세요. 전체 목록은 처음부터 다운로드하지 않습니다.';}
 $('load-research').addEventListener('click',async()=>{try{renderResearch(await api('/api/research'));$('load-research').hidden=true;}catch(e){$('research').textContent=e.message;}});
}
init().catch(e=>{ui.error.hidden=false;ui.error.textContent=e.message;$('global-summary').textContent='전체 자료 확인 실패 · 이전 목록은 표시하지 않습니다.';});
