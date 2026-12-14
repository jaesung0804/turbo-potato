'use strict';
(() => {
  const byId = id => document.getElementById(id);
  const region = byId('region'), district = byId('district'), month = byId('month'), query = byId('query');
  const root = new URL('../data/trades/', location.href);
  const number = new Intl.NumberFormat('ko-KR');
  const dateFormat = new Intl.DateTimeFormat('ko-KR', {
    timeZone:'Asia/Seoul', year:'numeric', month:'long', day:'numeric', hour:'2-digit', minute:'2-digit', hour12:false
  });
  const time = s => typeof s === 'string' && /(?:Z|[+-]\d\d:\d\d)$/.test(s) && Number.isFinite(Date.parse(s))
    ? dateFormat.format(new Date(s)) + ' KST' : '미확인';
  const count = n => Number.isSafeInteger(n) ? number.format(n) + '건' : '미확인';
  const day = s => typeof s === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(s) && !Number.isNaN(Date.parse(s))
    && new Date(s).toISOString().slice(0,10) === s;
  const element = (tag, value) => { const node=document.createElement(tag); node.textContent=value; return node; };
  const stateNames = {complete:'수집 성공', partial:'부분 수집', unavailable:'수집 미확인'};
  let manifest, pending, shown = [], displayed = 0, unit=null, back=null;
  const setState = msg => { byId('state').textContent=msg; };
  function clearRows() {
    pending?.abort(); pending=null; shown=[]; displayed=0;
    byId('error').hidden=true; byId('retry').hidden=true; byId('results').hidden=true;
    byId('trade-rows').replaceChildren(); setState('');
  }
  function failure(msg) {
    byId('error').textContent=msg; byId('error').hidden=false; byId('retry').hidden=false; setState('');
  }
  function sourceLine(source) {
    const p=element('p','출처 ');
    if (source && typeof source.label === 'string' && typeof source.url === 'string' && /^https:\/\//.test(source.url)) {
      const link=element('a',source.label); link.href=source.url; p.append(link);
    } else p.append('미확인');
    return p;
  }
  function showCoverage() {
    byId('period').textContent='계약일 조회 기간 ' + manifest.period.start+' ~ '+manifest.period.end
      +' · 수집본 최신 계약일 '+(manifest.max_contract_date || '미확인')+' · 수집 시각 '+time(manifest.observed_at);
    byId('provisional').textContent=manifest.provisional_month+' 계약은 잠정치입니다. 신고·공개 시차와 후속 해제·정정에 따라 달라질 수 있습니다.';
    byId('detail-period').textContent=manifest.detail_period.start+' ~ '+manifest.detail_period.end+' 계약 기준입니다. 단지별 최근 계약일과 가격은 취소 표시가 없는 거래로 집계했습니다.';
    const previous=manifest.published_year_comparison;
    if(previous) byId('comparison').textContent='2026년 계약 기준 · 종전 사이트('+previous.old_as_of+'까지) '+count(previous.old_count)
      +' → 이번 '+count(previous.new_count)+' · 순변동 '+count(previous.net_change)
      +'. 취소 표시는 '+count(previous.old_cancelled)+' → '+count(previous.new_cancelled)+' (순변동 '+count(previous.net_cancelled_change)
      +'). 개별 정정 건수 '+count(previous.confirmed_corrections)+'.';
    byId('coverage').replaceChildren(...manifest.regions.map(r=>{
      const box=document.createElement('article'), detail=document.createElement('details');
      detail.append(element('summary',r.label+' · '+stateNames[r.status]+' · 출처와 수집 내역'));
      detail.append(sourceLine(r.source || manifest.source));
      const attempted=Array.isArray(r.missing_partitions) ? r.missing_partitions.join(', ') : '';
      detail.append(element('p','원천 조회 성공 '+r.successful_partitions+'/'+r.expected_partitions+'단위 · 미수신 '+(attempted || (r.status==='complete'?'없음':'미확인'))));
      detail.append(element('p','수집 시각 '+time(r.observed_at)+' · 최신 계약일 '+(r.max_contract_date || '미확인')+' · 취소 표시 '+count(r.cancelled_count)));
      if (Number.isSafeInteger(r.received_count)) detail.append(element('p','원천 수신 '+count(r.received_count)));
      if (Number.isSafeInteger(r.summary_rows)) detail.append(element('p','최근 180일 신고 '+count(r.window_transactions)
        +' 중 지번 미확정 '+count(r.unassigned_window_transactions)+'은 지역 통계에만 포함했습니다. 공개 상세 '+number.format(r.summary_rows)+'개 그룹.'));
      const c=r.comparison;
      if (c) detail.append(element('p','직전 공개본의 같은 계약 기간과 비교 '+c.period_start+' ~ '+c.period_end+' · 기존 '+count(c.old_count)+' → 이번 '+count(c.new_count)
        +' · 순변동 '+count(c.net_change)+' · 취소 표시 '+count(c.old_cancelled)+' → '+count(c.new_cancelled)+' · 개별 정정 확인 '+count(c.confirmed_corrections)));
      box.append(detail); return box;
    }));
  }
  function showMonth() {
    const selectedMonth=month.value;
    byId('monthly').replaceChildren(...manifest.regions.map(r=>{
      const total=selectedMonth?r.monthly_count?.[selectedMonth]:r.row_count;
      const cancelled=selectedMonth?r.monthly_cancelled?.[selectedMonth]:r.cancelled_count;
      return element('p',r.label+' · '+(selectedMonth || '전체 기간')+' 신고 '+count(total)+' (취소 표시 '+count(cancelled)+' 포함)');
    }));
  }
  function populateDistricts() {
    const r=manifest.regions.find(item=>item.id===region.value);
    district.replaceChildren(new Option('시군구 선택',''),...(r?.districts || []).map(d=>new Option(d.label,d.id)));
    district.disabled=!r || !r.districts.length;
    byId('search').disabled=!r || !district.value;
    if (r?.status==='unavailable') setState(r.label+'의 검증된 자료가 없습니다.');
  }
  function selected() {
    const r=manifest.regions.find(item=>item.id===region.value);
    return {r,d:r?.districts.find(item=>item.id===district.value)};
  }
  async function loadShard(meta, r, d, signal) {
    if (!/^shards\/(?:[A-Za-z0-9_-]+\/)*[A-Za-z0-9_.-]+\.json$/.test(meta.path)
        || meta.path.split('/').includes('..') || !/^[a-f0-9]{64}$/.test(meta.sha256)) throw Error('메타데이터');
    const response=await fetch(new URL(meta.path,root),{signal});
    if (!response.ok) throw Error('HTTP '+response.status);
    const bytes=await response.arrayBuffer();
    const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
    if (hash!==meta.sha256) throw Error('파일 버전');
    const shard=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
    if (shard.schema_version!==1 || shard.snapshot_id!==manifest.snapshot_id || shard.region_id!==r.id
        || String(shard.district_id)!==String(d.id) || !Array.isArray(shard.rows) || shard.rows.length!==meta.rows) throw Error('자료 범위');
    const publicFields=new Set(['dong','complex','parcel','area_m2','floor','reported_count','cancelled_count','latest_contract_date','min_price_manwon','max_price_manwon']);
    const validSummary=t=>Object.keys(t).length===publicFields.size && Object.keys(t).every(k=>publicFields.has(k)) &&
        typeof t.dong==='string' && typeof t.complex==='string' && (t.parcel===null || typeof t.parcel==='string') &&
        Number.isFinite(t.area_m2) && t.area_m2>0 && (t.floor===null || Number.isInteger(t.floor)) &&
        Number.isSafeInteger(t.reported_count) && t.reported_count>=0 && Number.isSafeInteger(t.cancelled_count) &&
        t.cancelled_count>=0 && t.reported_count+t.cancelled_count>0 &&
        (t.reported_count===0 ? t.latest_contract_date===null && t.min_price_manwon===null && t.max_price_manwon===null :
          day(t.latest_contract_date) && t.latest_contract_date>=manifest.detail_period.start && t.latest_contract_date<=manifest.detail_period.end &&
          Number.isSafeInteger(t.min_price_manwon) && t.min_price_manwon>0 && Number.isSafeInteger(t.max_price_manwon) && t.max_price_manwon>=t.min_price_manwon);
    if (!shard.rows.every(validSummary)) throw Error('요약 필드');
    return shard.rows;
  }
  function nextPage() {
    const tbody=byId('trade-rows'), frag=document.createDocumentFragment();
    for (const t of shown.slice(displayed,displayed+50)) {
      const tr=document.createElement('tr');
      const columns=[
        ['최근 계약일',t.latest_contract_date || '비취소 거래 없음'],['단지',t.complex],['면적·층',String(t.area_m2)+'㎡ · '+(t.floor===null?'층 미확인':t.floor+'층')],
        ['가격 범위',t.reported_count===0?'비취소 가격 없음':t.min_price_manwon===t.max_price_manwon?number.format(t.min_price_manwon)+'만원':number.format(t.min_price_manwon)+' ~ '+number.format(t.max_price_manwon)+'만원'],
        ['건수','비취소 '+count(t.reported_count)+' · 취소 표시 '+count(t.cancelled_count)]
      ];
      for (const [label,value] of columns) {
        const td=element('td',value); td.dataset.label=label;
        if (label==='단지') {
          td.append(element('small',t.dong+(t.parcel?' '+t.parcel:'')));
          const {r,d}=selected(), target=CandidateLinks.normalize({region:r.id,district:d.id,district_name:d.label,dong:t.dong,complex:t.complex,parcel:t.parcel,area:t.area_m2});
          if(CandidateLinks.exact(target)) {
            const link=element('a',t.floor===null?'이 평형의 기존 근거 · 층 미확인':'이 평형·층의 기존 근거');
            link.href=CandidateLinks.href('evidence',target,{floor:t.floor});
            const small=document.createElement('small');small.append(link);td.append(small);
          }
        }
        if (label==='건수' && t.cancelled_count>0) td.className='cancelled';
        tr.append(td);
      }
      frag.append(tr);
    }
    tbody.append(frag); displayed=Math.min(displayed+50,shown.length); byId('more').hidden=displayed>=shown.length;
    const {r,d}=selected(); setState(r.label+' '+d.label+' · '+number.format(shown.length)+'개 단지·면적·층 그룹 중 '+number.format(displayed)+'개 표시'
      +(r.status==='partial'?' · 부분 수집 범위':''));
  }
  function saveLocation() {
    const u=new URL(location.href);u.search='';
    for(const [k,v] of [['region',region.value],['district',district.value],['month',month.value],['q',query.value.trim()]]) if(v) u.searchParams.set(k,v);
    if(unit) {
      for(const [k,v] of Object.entries(unit)) if(v) u.searchParams.set(k,v);
      if(byId('unit-floor').value.trim()) u.searchParams.set('floor',byId('unit-floor').value.trim());
    }
    if(back) u.searchParams.set('return',back);
    if (u.href!==location.href) history.pushState(null,'',u);
  }
  async function lookup(save) {
    clearRows(); const {r,d}=selected(); if (!r || !d) return;
    const floor=unit ? byId('unit-floor').value.trim() : '';
    if(floor && !/^-?\d{1,8}$/.test(floor)) {
      byId('unit-floor').setAttribute('aria-invalid','true'); setState('층은 부호를 포함한 정수로 입력하세요.'); return;
    }
    byId('unit-floor').removeAttribute('aria-invalid');
    if(save) saveLocation();
    const controller=new AbortController();pending=controller;
    const term=query.value.trim().normalize('NFKC').toLocaleLowerCase('ko-KR');
    setState(r.label+' '+d.label+' 거래를 확인하고 있습니다.');
    try {
      const records=[];
      for (const meta of d.shards) {
        const rows=await loadShard(meta,r,d,controller.signal);
        for(const t of rows) {
          const match=unit ? CandidateLinks.clean(t.dong)===unit.dong && CandidateLinks.clean(t.complex)===unit.complex &&
            CandidateLinks.parcel(t.parcel)===unit.parcel && CandidateLinks.area(t.area_m2)===unit.area && (!floor || t.floor===Number(floor)) :
            [t.complex,t.dong].some(v=>v.normalize('NFKC').toLocaleLowerCase('ko-KR').includes(term));
          if(match) records.push(t);
        }
      }
      if(controller!==pending) return;
      shown=records.sort((a,b)=>(b.latest_contract_date || '').localeCompare(a.latest_contract_date || ''));
      if(!shown.length) {setState('이 조건에 맞는 그룹을 최근 180일 수집 범위에서 찾지 못했습니다.'+(r.status==='partial'?' 일부 자료 미수신.':''));return;}
      byId('results').hidden=false;nextPage();
    } catch(err) {
      if(controller===pending) failure('선택한 시군구의 거래자료를 확인하지 못했습니다. 다시 확인해 주세요.');
    }
  }
  function clearUnit() {
    unit=null;byId('unit-filter').hidden=true;byId('unit-floor').value='';byId('unit-floor').removeAttribute('aria-invalid');
    query.disabled=false;
  }
  function restore() {
    clearRows(); const params=new URLSearchParams(location.search);
    clearUnit();back=CandidateLinks.safeReturn(params.get('return')) ? params.get('return') : null;
    CandidateLinks.setReturn(byId('return-selection'),back);
    region.value=params.get('region')||'';populateDistricts();district.value=params.get('district')||'';
    month.value=params.get('month')||'';query.value=(params.get('q')||'').slice(0,80);
    showMonth();
    if(['complex','dong','parcel','area','scopeOnly','floor','district_name'].some(k=>params.has(k))) {
      const v=CandidateLinks.normalize(Object.fromEntries(params)), r=manifest.regions.find(item=>item.id===region.value);
      const matches=(r?.districts || []).filter(d=>(!v.district || String(d.id)===v.district) &&
        (!v.district_name || CandidateLinks.clean(d.label)===v.district_name));
      if(params.has('scopeOnly') || (params.has('district') && !v.district) || !CandidateLinks.exact(v) || matches.length!==1) {
        district.value=''; byId('search').disabled=true;
        setState('주소와 정확한 면적을 연결할 수 없습니다. 시도·시군구를 직접 선택해 조회하세요.');return;
      }
      district.value=matches[0].id;unit={...v,district:district.value};query.value='';query.disabled=true;
      byId('unit-filter').hidden=false;byId('unit-floor').value=params.get('floor')||'';
      byId('unit-name').textContent=matches[0].label+' '+v.dong+' '+v.parcel+' '+v.complex+' · 전용 '+v.area+'㎡';
    }
    byId('search').disabled=!district.value;
    if(district.value) lookup(false); else if(!region.value) setState('시도와 시군구를 선택해 주세요.');
  }
  async function loadManifest() {
    clearRows();
    try {
      const res=await fetch(new URL('manifest.json',root),{cache:'no-cache'});
      if(!res.ok) throw Error('HTTP '+res.status);
      const m=await res.json();
      if(m.schema_version!==1 || m.detail_kind!=='complex_exact_area_floor_aggregate' || !m.snapshot_id || !day(m.period?.start) || !day(m.period?.end) || m.period.start>m.period.end
        || m.detail_period?.days!==180 || !day(m.detail_period.start) || !day(m.detail_period.end)
        || !/^\d{4}-\d{2}$/.test(m.provisional_month) || !Array.isArray(m.regions) || !m.regions.length
        || !m.regions.every(r=>Object.hasOwn(stateNames,r.status) && Array.isArray(r.districts))) throw Error('자료 명세');
      manifest=m;showCoverage();
      region.replaceChildren(new Option('시도 선택',''),...m.regions.map(r=>new Option(r.label,r.id)));
      const months=[], first=new Date(m.period.start+'T00:00:00Z'); first.setUTCDate(1);
      for(let last=new Date(m.period.end+'T00:00:00Z');first<=last;first.setUTCMonth(first.getUTCMonth()+1)) months.unshift(first.toISOString().slice(0,7));
      month.replaceChildren(new Option('전체 기간',''),...months.map(v=>new Option(v,v)));
      region.disabled=false;month.disabled=false; restore();
    } catch(err) {
      manifest=null; region.disabled=true;district.disabled=true;month.disabled=true;byId('search').disabled=true;
      byId('period').textContent='거래자료의 수집 범위와 시각을 확인할 수 없습니다.';
      failure('공개 거래자료 목록을 불러오지 못했습니다. 다시 확인해 주세요.');
    }
  }
  byId('clear-unit').addEventListener('click',()=>{clearRows();clearUnit();saveLocation();query.focus();setState('선택한 시군구에서 단지명이나 법정동을 검색하세요.');});
  byId('unit-floor').addEventListener('input',clearRows);
  region.addEventListener('change',()=>{clearRows();clearUnit();populateDistricts();});
  district.addEventListener('change',()=>{clearRows();clearUnit();byId('search').disabled=!district.value;});
  month.addEventListener('change',()=>{showMonth();const u=new URL(location.href);
    if(month.value) u.searchParams.set('month',month.value);else u.searchParams.delete('month');
    if(u.href!==location.href) history.pushState(null,'',u);
  });query.addEventListener('input',clearRows);
  byId('filters').addEventListener('submit',e=>{e.preventDefault();lookup(true);});
  byId('retry').addEventListener('click',()=>manifest?lookup(false):loadManifest());
  byId('more').addEventListener('click',nextPage);
  window.addEventListener('popstate',()=>{if(manifest) restore();});
  loadManifest();
})();
