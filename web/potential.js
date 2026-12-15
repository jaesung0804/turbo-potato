const Potential = (() => {
  const esc=ResultPages.escape;
  const state={data:null,search:'',region:'all',district:[],min:null,max:null,area:[],top:100,trades:3,sort:'rank',lag:'all',selected:null};
  const number=value=>value===''?null:Number.isFinite(Number(value))?Number(value):null;
  const signed=value=>Number.isFinite(value)?`${value>0?'+':''}${value.toFixed(2)}%`:'표본 부족';
  const price=value=>Number.isFinite(value)?`${value.toLocaleString('ko-KR',{maximumFractionDigits:4})}억`:'미확인';
  function filterRows(rows,filters) {
    const query=filters.search.trim().toLocaleLowerCase();
    return rows.filter(r=>(!query||`${r.key} ${r.district} ${r.dong} ${r.name}`.toLocaleLowerCase().includes(query))
      && (!filters.region || filters.region==='all' || r.gu.startsWith(filters.region))
      && FilterSelect.matches(filters.district,r.gu)
      && (filters.min==null||r.entry_reference_oku>=filters.min) && (filters.max==null||r.entry_reference_oku<=filters.max)
      && FilterSelect.matches(filters.area,r.area<=60?'small':r.area<=85?'medium':'large')
      && r.top_percent<=filters.top && r.entry_n>=(filters.trades??3) && (filters.lag!=='stable'||r.lag_sensitivity?.both_top_decile===true))
      .sort((a,b)=>(filters.sort==='price'?a.entry_reference_oku-b.entry_reference_oku:filters.sort==='trades'?b.entry_n-a.entry_n:a.research_rank-b.research_rank)||a.research_rank-b.research_rank);
  }
  function geographyHtml(g) {
    const pct=x=>Number.isFinite(x)?x.toFixed(2)+'%':'—';
    const fmt=n=>n.toLocaleString('ko-KR');
    const primary=g.history.filter(r=>r.lag===31).map(r=>
      `<b>${r.method==='v2'?'v2':'180일 거래량'}</b> 관측률 ${pct(r.observation)} · 관측분 적중률 ${pct(r.hit)}`);
    const rows=g.history.map(r=>`<tr><th>${r.lag}일 · ${r.method==='v2'?'v2':'거래량'}</th><td>${fmt(r.selected)}</td><td>${fmt(r.observed)}</td><td>${fmt(r.hits)}</td><td>${pct(r.observation)}</td><td>${pct(r.hit)}</td></tr>`).join('');
    return `<b>서울 25구·경기 31시군 · 3~20층 · 같은 전용면적 180일 3건 이상</b>
      <p>공시 시차 31일 가정 · 61일에도 상위 10% 유지 ${fmt(g.both_top)} / ${fmt(g.top)}개 · 이번 후보의 18~24개월 결과는 미관측(—)</p>
      <p>과거 7개 판단일 평균 · 31일 기본 가정<br>${primary.join('<br>')}</p>
      <p><strong>관측률과 관측된 후보가 달라 성능 우위는 미확정입니다.</strong> 소급 계산에는 사후 정정이 포함될 수 있습니다.</p>
      <details><summary>시차별 선정·관측·적중 분모와 계산 방법</summary>
        <div class="table-scroll"><table><thead><tr><th>선정 기준</th><th>선정</th><th>관측</th><th>적중</th><th>관측률</th><th>적중률</th></tr></thead><tbody>${rows}</tbody></table></div>
        <p>2021년 7월~2024년 7월 반기별 재사용 평가입니다. 건수는 합계, 비율은 각 판단일의 관측/선정, 적중/관측을 각각 동일 가중 평균했습니다. 공통 적격에서 상위 10%를 내림해 뽑고 동률은 식별키 순입니다.</p>
        <p>같은 시군구·15㎡ 구간에서 본인 단지를 제외한 5개 이상 단지의 중앙 로그 변화를 넘으면 적중입니다. 결과가 없으면 적중률에서 제외합니다. 거래별 최초 공표와 정정 시점은 모두 확인할 수 없습니다.</p>
      </details>
      <p><a href="potential.html?asof=published">이전 서울·광명 12월 사전 산출본</a> · <a href="potential-validation.html#lag-study">이전 범위의 검증 기록</a></p>`;
  }
  function observationNote(row,g) {
    if(!g)return '';
    const city=row.district.split(' ')[0],c=g.cities[city];
    const past=c && c.selected_observed===0 ?
      ` · 과거 7개 판단일의 ${city} v2 선정 ${c.selected}개 중 결과 미관측 · 적중률 —` : '';
    const sparse=row.peer_complexes<5?' · 진입 시 비교 단지 5개 미만':'';
    const parcel=row.parcel_confirmed?'':' · 지번 미확정';
    return '18~24개월 결과 — (관측 전)'+sparse+parcel+past;
  }
  function evidenceHtml(row,data) {
    const labels=Object.fromEntries(data.features.map(f=>[f.key,f.label]));
    const lag=row.lag_sensitivity;
    const drivers=(row.drivers??[]).map(d=>`<span class="driver-chip">${esc(labels[d.key]??d.key)} <b>${d.direction==='positive'?'↑':'↓'}</b></span>`).join('');
    const facts=[['반기 가격 변화',signed(row.momentum_pct)],['주변 대비 반기 추세',signed(row.relative_momentum_pct)],['최근 90일 / 365일 거래',Number.isFinite(row.n90)?`${row.n90} / ${row.n365}건`:'미확인'],['마지막 계약 경과',Number.isFinite(row.last_age)?`${row.last_age}일`:'미확인']];
    return `${data.geography?`<p class="observation-note">${esc(observationNote(row,data.geography))}</p>`:''}<div class="potential-detail-grid">${facts.map(([label,value])=>`<div><span>${label}</span><strong>${value}</strong></div>`).join('')}</div>${drivers?`<p><b>이 후보의 예상 상대 변화를 움직인 주요 지표</b></p><div class="driver-chips">${drivers}</div><p>↑는 모델의 예상 상대 변화를 높이는 방향, ↓는 낮추는 방향입니다. 지표 간 관계를 함께 학습한 결과입니다.</p>`:''}${lag?`<div class="lag-comparison"><b>공시 시차를 61일로 늘려 보면</b><p>${lag.alternate_eligible?`전체 ${data.lag_sensitivity.cohort_size.toLocaleString('ko-KR')}개 중 ${lag.alternate_rank.toLocaleString('ko-KR')}위 · 상위 ${lag.alternate_top_percent.toFixed(1)}%`:'더 오래된 자료만 사용하면 거래 이력 조건을 충족하지 못합니다.'}</p><p>현재 순위와 나란히 비교해 시차 가정에 따라 후보가 얼마나 달라지는지 확인합니다.</p></div>`:''}`;
  }
  function rowHtml(row,data,expanded=false,paths=null) {
    const link=`index.html?search=${encodeURIComponent(row.key)}`;
    return `<li class="potential-card"><button class="potential-card-toggle" type="button" data-potential-key="${esc(row.key)}" aria-expanded="${expanded}"><span class="potential-card-main"><span class="potential-location">${esc(row.district)} ${esc(row.dong)} · 전용 ${row.area}㎡</span><strong>${esc(row.name)}</strong><span class="potential-card-facts">판단 전 대표가격 <b>${price(row.entry_reference_oku)}</b><span>180일 거래 ${row.entry_n}건</span></span></span><span class="potential-rank"><small>전체 ${data.cohort_size.toLocaleString('ko-KR')}개 중</small><b>${row.research_rank.toLocaleString('ko-KR')}위</b><span>상위 ${row.top_percent<.1?row.top_percent.toFixed(2):row.top_percent.toFixed(1)}%</span></span></button>${row.lag_sensitivity?.both_top_decile?'<p class="lag-badge">31일·61일 공시 지연 가정에서 모두 상위 10%</p>':''}${expanded?`<div class="potential-card-detail"><div class="potential-detail-grid"><div><span>예상 상대 가격 변화</span><strong>${signed(row.predicted_relative_change_pct)}</strong></div><div><span>결과를 비교할 기간</span><strong>${esc(data.outcome_start.slice(0,7))} ~ ${esc(data.outcome_end.slice(0,7))}</strong></div></div><p>${esc(data.target_meaning)} 절대 수익률과 구분해 읽으세요.</p>${evidenceHtml(row,data)}<p>${esc(data.entry_reference_meaning)}</p><p>${paths?`<a class="action-link" href="${esc(paths.trades)}">${paths.exact?'최근 신고 실거래':'시군구를 선택해 실거래 조회'}</a> · <a class="action-link" href="${esc(paths.evidence)}">${paths.exact?'면적·층별 거래 및 입지 근거':'지역·주소로 근거 찾기'}</a> · `:''}<a class="action-link" href="${esc(paths?.home || link)}">이 평형의 모델 가격 비교</a></p></div>`:''}</li>`;
  }
  const controls={search:'search',region:'region',district:'district','price-min':'min','price-max':'max',area:'area',top:'top',trades:'trades',sort:'sort',lag:'lag'};
  const defaults={search:'',region:'all',district:[],min:null,max:null,area:[],top:100,trades:3,sort:'rank',lag:'all',selected:null};
  let pageNumber=1;
  function stateUrl() {
    const u=new URL(location.href);
    for(const key of [...Object.values(controls),'page','selected']) u.searchParams.delete(key);
    for(const key of Object.values(controls)){
      const value=state[key];
      if(Array.isArray(value)) value.forEach(v=>u.searchParams.append(key,v));
      else if(value!=null && value!==defaults[key]) u.searchParams.set(key,value);
    }
    if(pageNumber>1)u.searchParams.set('page',pageNumber);
    if(state.selected)u.searchParams.set('selected',state.selected);
    return u;
  }
  function save(push) {
    const u=stateUrl();
    if(u.href!==location.href)history[push?'pushState':'replaceState'](null,'',u);
  }
  function districtChoices() {
    const rows=state.data.rows.filter(r=>state.region==='all'||r.gu.startsWith(state.region));
    const choices=[...new Map(rows.map(r=>[r.gu,r.district])).entries()]
      .sort((a,b)=>a[1].localeCompare(b[1],'ko')).map(([value,label])=>({value,label}));
    state.district=FilterSelect.retain(state.district,choices);
    FilterSelect.set('potential-district',state.district,choices);
  }
  function restore() {
    const p=new URLSearchParams(location.search);
    Object.assign(state,defaults);
    for(const [id,key] of Object.entries(controls)){
      const control=document.getElementById('potential-'+id);
      if(key==='district')districtChoices();
      if(Array.isArray(defaults[key])){
        const legal=new Set([...control.options].map(o=>o.value));
        state[key]=p.getAll(key).filter(k=>legal.has(k));FilterSelect.set(control.id,state[key]);
      }else{
        if(p.has(key)){
          const v=p.get(key);
          if(['min','max','top','trades'].includes(key)){if(number(v)!==null)state[key]=number(v);}
          else if(key==='search')state[key]=v.slice(0,160);
          else if([...control.options].some(o=>o.value===v))state[key]=v;
        }
        control.value=state[key]??'';
      }
    }
    const rows=filterRows(state.data.rows,state),idx=rows.findIndex(r=>r.key===p.get('selected'));
    state.selected=idx>=0?rows[idx].key:null;
    pageNumber=idx>=0?Math.floor(idx/30)+1:Math.max(1,Number(p.get('page'))||1);
    ResultPages.set('potential-list',pageNumber);render();
    if(p.getAll('district').some(code=>!state.district.includes(code)) ||
       (p.has('region') && p.get('region')!==state.region)){
      document.getElementById('potential-result-count').append(' · 이 공개본에서 지원하지 않는 저장 지역은 필터에서 제외했습니다.');
    }
    if(p.has('selected') && idx<0){
      const notice=document.getElementById('potential-result-count');
      notice.append(' · 저장한 후보가 이 기준일과 검색 조건에 없습니다.');
      if(state.data.geography){
        const link=document.createElement('a'),target=new URL(location.href);
        target.searchParams.set('asof','published');
        link.href=target.href;
        link.textContent=' 이전 서울·광명 12월 후보에서 찾기';
        notice.append(link);
      }
    }
  }
  function paths(row) {
    const unit=CandidateLinks.fromCandidate(row.parcel_confirmed===false?{...row,lot:''}:row),back=stateUrl(),home=new URL('index.html',location.href);
    home.searchParams.set('search',row.key);home.searchParams.set('district',row.gu);
    if(back.searchParams.get('modelEdition')==='previous')home.searchParams.set('modelEdition','previous');
    home.searchParams.set('return',back.pathname+back.search);
    return {exact:Boolean(CandidateLinks.exact(unit)),home:home.href,trades:CandidateLinks.href('trades',unit,{back:back.href}),evidence:CandidateLinks.href('evidence',unit,{back:back.href})};
  }
  function render(reset=false) {
    if(!state.data)return;
    if(reset)ResultPages.reset();
    const rows=filterRows(state.data.rows,state),page=ResultPages.view('potential-list',rows,30);
    pageNumber=page.page;
    document.getElementById('potential-result-count').textContent=`조건에 맞는 ${rows.length.toLocaleString('ko-KR')}개 평형 · 전체 ${state.data.cohort_size.toLocaleString('ko-KR')}개`;
    document.getElementById('potential-list').innerHTML=page.rows.length?page.rows.map(r=>rowHtml(r,state.data,state.selected===r.key,state.selected===r.key?paths(r):null)).join(''):'<li class="empty-state">현재 조건에 맞는 후보가 없습니다. 지역·가격 또는 순위 범위를 넓혀 보세요.</li>';
  }
  function theme(enabled){document.body.classList.toggle('dark-mode',enabled);document.getElementById('potential-theme').textContent=enabled?'라이트':'다크';document.getElementById('potential-theme').setAttribute('aria-pressed',String(enabled));}
  function fiveYearHtml(result) {
    if(!result)return '';
    return `<p>${Number(result.raw_rows_added).toLocaleString('ko-KR')}건의 과거 매매를 추가해 ${Number(result.model_test_origins)}개 판단 시점에서 5년 모형을 시험했습니다. 모델과 단순 소외 후보의 관측 조건을 모두 충족한 시점은 ${Number(result.common_eligible_origins)}개로, 채택에 필요한 ${Number(result.required_common_origins)}개보다 적었습니다.</p><div class="potential-detail-grid"><div><span>공통 유효 시점 · 모델 상대 변화 중앙값</span><strong>${signed(result.model_median_excess_pct)}</strong></div><div><span>같은 시점 · 단순 소외 후보</span><strong>${signed(result.benchmark_median_excess_pct)}</strong></div></div><p>${esc(result.outcome_window)}로 비교한 결과입니다. 현재 후보는 검증 범위가 더 넓은 18~24개월 모델을 유지합니다.</p><p>${esc(result.meaning??'')} ${esc(result.next_direction??'')}</p>`;
  }
  function pathValidationHtml(result) {
    if(!result)return '';
    const rows=result.by_horizon.map(h=>`<tr><th>${h.horizon_months}개월</th><td>${h.common_eligible_origins}개</td><td>${signed(h.model_equal_origin_mean_median_excess_pct)}</td><td>${signed(h.baseline_equal_origin_mean_median_excess_pct.laggard)}</td></tr>`).join('');
    return `<p><b>${result.passed?'사전 연구 기준 통과 · 운영 순위는 별도 검증 후 변경':'실험 완료 · 사전 기준 미통과'}</b></p><p>같은 후보를 미리 선택하고 24·36·48·60개월마다 직전 12개월 거래가격을 확인했습니다. ${result.model_test_origins}개 판단 시점의 모형을 시험했으며, 결과가 없는 후보를 실패나 수익률 0으로 채우지 않았습니다.</p><div class="table-scroll"><table><thead><tr><th>확인 시점</th><th>공통 관측 조건 충족 · 최소6개 필요</th><th>모형 상대 변화</th><th>단순 소외 후보</th></tr></thead><tbody>${rows}</tbody></table></div><p>표는 공통 관측 조건을 충족한 시점별 단지 중앙값을 같은 비중으로 평균한 값입니다. 확인 가능한 후보만의 결과이며, 실제 매매차익이나 독립적인 시장 국면 수를 뜻하지 않습니다.</p><p>상대 10% 이상이 처음 관측된 체크포인트도 보조 분석했습니다. 관측 공백과 미확인 후보를 보존하며, 5년 안의 최고가에 팔았다고 가정하지 않습니다. 이 실험의 점수를 현재 18~24개월 후보에 합산하지 않았습니다.</p>`;
  }
  function renderInfo(data){
    const capital=data.capital_retraining;
    document.getElementById('capital-expansion-validation').hidden=!capital;
    document.getElementById('old-capital-link').hidden=!capital;
    const box=document.getElementById('geography');
    if(data.geography){
      box.innerHTML=geographyHtml(data.geography);
      box.hidden=false;
    }
    document.getElementById('capital-expansion-status').textContent=capital?.headline??'';
    document.getElementById('capital-expansion-detail').textContent=capital?.detail??'';
    document.getElementById('capital-expansion-results').innerHTML=capital?`<div class="table-scroll"><table><thead><tr><th>고정 사양</th><th>같은 판단 시점의 상대 변화 중앙값</th><th>선정 후보 관측률 중앙값</th></tr></thead><tbody>${capital.comparison.map(r=>`<tr><th>${esc(r.label)}</th><td>${signed(r.excess_pct)}</td><td>${r.observation_rate_pct==null?'—':r.observation_rate_pct.toFixed(1)+'%'}</td></tr>`).join('')}</tbody></table></div><p class="score-note">${esc(capital.comparison_note)}</p>`:'';
    document.getElementById('potential-origin').textContent=data.origin;
    document.getElementById('five-year-validation').hidden=!data.five_year_validation;
    document.getElementById('five-year-results').innerHTML=fiveYearHtml(data.five_year_validation);
    document.getElementById('path-validation').hidden=!data.path_validation;
    document.getElementById('path-results').innerHTML=pathValidationHtml(data.path_validation);
    const refresh=data.refresh;
    document.getElementById('potential-refresh').textContent='수동 갱신 · 월별 판단 시점의 예측을 보존합니다. 동일 월을 덮어쓰지 않으며, 검증 실패 시 이전 공개 후보를 유지합니다.';
    const households=data.household_register;
    document.getElementById('household-register').hidden=!households;
    document.getElementById('household-register-status').textContent=households?`공식 단지 ID ${households.official_complexes.toLocaleString('ko-KR')}개, 양수 전체 세대수 ${households.positive_households.toLocaleString('ko-KR')}개를 확보했습니다. ${households.meaning}`:'';
    document.getElementById('potential-cutoff').textContent=data.feature_cutoff;
    document.getElementById('potential-total').textContent=data.cohort_size.toLocaleString('ko-KR');
    document.getElementById('potential-status').textContent=`판단 기준일 ${data.origin} · 실제 산출 ${new Date(data.created_at).toLocaleString('ko-KR',{timeZone:'Asia/Seoul',hour12:false})} (한국시간). ${data.geography?'서울·경기 소급 산출':'이전 서울·광명 공개본'} · 같은 면적의 180일 매매 3건 이상.`;
    document.getElementById('potential-weighting').textContent=data.weighting;
    const names=Object.fromEntries(data.features.map(f=>[f.key,f.label]));
    document.getElementById('potential-importance').innerHTML=(data.feature_importance??[]).slice().sort((a,b)=>b.mean_abs_shap_share_pct-a.mean_abs_shap_share_pct).map(f=>`<div class="importance-row"><span>${esc(names[f.key]??f.key)}</span><b>${f.mean_abs_shap_share_pct.toFixed(1)}%</b><meter min="0" max="100" value="${f.mean_abs_shap_share_pct}" aria-label="${esc(names[f.key]??f.key)} 모델 의존도"></meter></div>`).join('');
    document.getElementById('potential-importance-note').textContent=data.importance_meaning??'';
    document.getElementById('potential-features').innerHTML=data.features.map(f=>`<p><b>${esc(f.label)}</b><br>${esc(f.description)}</p>`).join('');
    document.getElementById('potential-validation-rows').innerHTML=data.validation.map(v=>`<tr><th>${esc(v.origin.slice(0,7))}</th><td>${v.selected}</td><td>${v.observed}</td><td>${v.missing}</td><td>${signed(v.median_excess_pct)}</td></tr>`).join('');
    document.getElementById('potential-lag-assumption').textContent=data.availability_assumption??'';
    const audit=data.reporting_lag_audit;
    document.getElementById('potential-reporting-audit').textContent=audit?`실제 공개 시차 관측: ${audit.window_days.toFixed(1)}일 동안 새 공개 기록 ${audit.new_public_signatures.toLocaleString('ko-KR')}개를 확보했습니다. 현재는 31·61일 가정을 비교하며, 실제 지연 분포로 학습한 보정치는 아직 적용하지 않습니다.`:'';
    document.getElementById('potential-scope').textContent=`${data.scope}. 거래가 없는 후보의 최종 성과는 확인되지 않았으며, 관측된 후보의 중앙값입니다. 실제 공시 시차의 분포 보정은 관측 자료가 더 필요합니다.`;
  }
  function exportRows(){
    const rows=filterRows(state.data.rows,state);
    const g=state.data.geography;
    ResultPages.downloadCsv(`apartment-potential-${g?'seoul-gg-':''}${state.data.origin}.csv`,['판단 기준일','실거래 반영 마감','전체 순위','전체 중 상위(%)','지역','동','단지','전용면적(㎡)','판단 전 대표가격(억)','180일 거래수','예상 상대 가격 변화(%)','61일 지연 가정 순위','31·61일 모두 상위10%','결과 시작','결과 종료','식별키',...(g?['관측 상태','실현 초과변화(%)']:[])],rows.map(r=>[state.data.origin,state.data.feature_cutoff,r.research_rank,r.top_percent,r.district,r.dong,r.name,r.area,r.entry_reference_oku,r.entry_n,r.predicted_relative_change_pct,r.lag_sensitivity?.alternate_rank,r.lag_sensitivity?.both_top_decile,state.data.outcome_start,state.data.outcome_end,r.key,...(g?[observationNote(r,g),null]:[])]));
  }
  function wire(){
    let timer;
    for(const [id,key] of Object.entries(controls)) {
      const multi=['district','area'].includes(key),control=document.getElementById(`potential-${id}`);
      control.addEventListener(multi?'change':'input',event=>{
        state[key]=multi?FilterSelect.read(control.id):['min','max','top','trades'].includes(key)?number(event.target.value):event.target.value;
        if(key==='region')districtChoices();
        state.selected=null;clearTimeout(timer);timer=setTimeout(()=>{render(true);save(false);},120);
      });
    }
    document.getElementById('potential-reset').addEventListener('click',()=>{
      clearTimeout(timer);
      Object.assign(state,{search:'',region:'all',district:[],min:null,max:null,area:[],top:100,trades:3,sort:'rank',lag:'all',selected:null});
      districtChoices();
      for(const [id,key] of Object.entries(controls)) {
        if(['district','area'].includes(key))FilterSelect.set(`potential-${id}`,[]);
        else document.getElementById(`potential-${id}`).value=state[key]??'';
      }
      render(true);save(true);
    });
    document.getElementById('potential-export').addEventListener('click',exportRows);
    document.getElementById('potential-theme').addEventListener('click',()=>{const enabled=!document.body.classList.contains('dark-mode');theme(enabled);try{localStorage.setItem('realEstateDashboardDarkMode',enabled?'1':'0');}catch(_){}});
    document.body.addEventListener('click',event=>{const page=event.target.closest('[data-page-list]');if(page){clearTimeout(timer);state.selected=null;ResultPages.set(page.dataset.pageList,page.dataset.page);render();save(true);document.getElementById('potential-list').scrollIntoView({block:'start'});return;}const row=event.target.closest('[data-potential-key]');if(row){clearTimeout(timer);state.selected=state.selected===row.dataset.potentialKey?null:row.dataset.potentialKey;render();save(true);const button=[...document.querySelectorAll('[data-potential-key]')].find(b=>b.dataset.potentialKey===row.dataset.potentialKey);button?.focus({preventScroll:true});}});
    document.body.addEventListener('change',event=>{const input=event.target.closest('[data-page-input]');if(input){clearTimeout(timer);state.selected=null;ResultPages.set(input.dataset.pageInput,input.value);render();save(true);document.getElementById('potential-list').scrollIntoView({block:'start'});}});
  }
  async function init(){
    try{theme(localStorage.getItem('realEstateDashboardDarkMode')==='1');}catch(_){theme(false);}
    wire();
    const response=await fetch('data/dashboard_manifest.json',{cache:'no-cache'});if(!response.ok)throw Error('후보 자료 목록을 불러오지 못했습니다. 새로고침해 주세요.');
    const manifest=DashboardData.chooseSnapshot(await response.json());EstateReleaseStatus.render(manifest);if(!manifest.potential)throw Error('이 배포본에는 잠재력 후보 자료가 아직 없습니다.');
    const data=await DashboardData.compressed(manifest.potential);if(data.schema_version!==1||!Array.isArray(data.rows)||data.rows.length!==data.cohort_size)throw Error('후보 자료 건수가 일치하지 않습니다.');
    if(manifest.potential_release && !manifest.selected_model_edition &&
       (manifest.potential.sha256!==manifest.potential_release.sha256 || !data.geography)){
      throw Error('서울·경기 공개본의 검증 정보가 일치하지 않습니다.');
    }
    state.data=data;renderInfo(data);FilterSelect.init();restore();window.addEventListener('popstate',restore);
  }
  return {init,geographyHtml,observationNote,filterRows,rowHtml,number,signed,fiveYearHtml,pathValidationHtml};
})();
Potential.init().catch(error=>{document.getElementById('potential-status').textContent=error.message;document.querySelector('.potential-data-info').open=true;});
