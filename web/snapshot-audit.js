/* The current statistics, the sealed forward cohort and the archived studies have distinct dates. */
(() => {
  const box=document.querySelector('[data-audit]');
  if(!box)return;
  const fmt=(v,d=0)=>Number.isFinite(v)?v.toLocaleString('ko-KR',{minimumFractionDigits:d,maximumFractionDigits:d}):'미관측';
  const pct=(v,d=2)=>Number.isFinite(v)?fmt(v,d)+'%':'미산출';
  const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const regions={'11':'서울','41':'경기','28':'인천',all:'수도권'};
  const order=['11','41','28','all'];
  function table(caption,headers,rows) {
    return `<div class="audit-table" role="region" aria-label="${esc(caption)}" tabindex="0"><table>
       <caption>${esc(caption)}</caption><thead><tr>${headers.map(x=>`<th scope="col">${esc(x)}</th>`).join('')}</tr></thead>
       <tbody>${rows.map(row=>'<tr>'+row.map((x,i)=>i?`<td>${esc(x)}</td>`:`<th scope="row">${esc(x)}</th>`).join('')+'</tr>').join('')}</tbody></table></div>`;
  }
  function tiles(list) {
    return '<div class="audit-tiles">'+list.map(([title,value,note])=>`<div><span>${esc(title)}</span><b>${esc(value)}</b><small>${esc(note)}</small></div>`).join('')+'</div>';
  }
  function scope(data,m) {
    const {coverage:c,ledger:l,access:a}=data;
    const diff=(k,f)=>fmt(c.before[k][f])+' → '+fmt(c.after[k][f]);
    return `<h2>수도권 저평가 비교 범위</h2>
      <p>2026년 12월 14일 한국시간 수동 수집. 통계와 비교 거래의 최신 계약일은 ${esc(m.generated_at)}입니다. 이후 접수된 신고와 취소에 따라 달라질 수 있습니다.</p>
      ${tiles([['가격 기준일','2026.12.01','모델 입력 10월 31일까지'],['90일 비교 거래','09.13 ~ 12.11','같은 단지와 전용면적의 중앙가'],['전체 평형',fmt(c.after.all.types)+'개','2026년 거래가 있는 82개 시군구'],['기본 조건',fmt(c.after.all.evidence)+'개','두 기간에 거래가 각각 3건 이상']])}
      <p>기존 가격 비교도 서울·경기·인천을 포함했습니다. 이번에는 수도권 83개 시군구를 다시 확인했습니다. 옹진군은 올해 해당 자료의 적격 거래가 없어 점수를 부여하지 않았습니다. 이 검증 자료의 상승잠재력은 이전 서울·광명 범위입니다.</p>
      ${table('직전 공개본 → 이번 공개본, 전용면적별 개수',['지역','전체','P50 산출','가격 비교점수','기본 조건'],order.map(k=>[regions[k],...['types','valued','scored','evidence'].map(f=>diff(k,f))]))}
      <p>이전 평형 ${fmt(c.retained_p50)}개의 월초 P50을 유지했습니다. ${fmt(c.vintages.mid_month_extension)}개는 12월 14일에 추가로 계산했습니다. 점수 상위 100개 중 ${fmt(c.top100_overlap)}개가 직전 공개본과 겹칩니다. 표본이 달라져 같은 매물의 수익률로 해석할 수 없습니다.</p>
      <details><summary>학교, 주차, 역과 생활시설 대조 결과</summary>
      <p>2026년 단지 식별자 ${fmt(a.active.complexes)}개 중 지번·이름·승인연도가 일치한 ${fmt(a.active.geocoded)}개만 좌표를 연결했습니다. 주차 대수는 ${fmt(a.active.parking)}개에 표시하며 자료가 충돌한 ${fmt(a.active.conflicts)}개는 비워 둡니다.</p>
      <p>단지 기준점(2024.10)에서 운영 초등학교(2026.03.20)까지 직선거리, 500m 안의 상가(2026.03)를 셉니다. 배정학교와 보행 경로는 별도 확인이 필요합니다. 지하철 ${fmt(a.active.subway_band)}개와 버스 ${fmt(a.active.bus_band)}개는 자료일 미상의 K-apt 도보 구간입니다. 통근 기록과 실제 매물은 개인 입력으로만 비교합니다.</p>
      <a href="static-location.html#walk-review">문래 보행 42개 경로의 검토 상태</a></details>`;
  }
  function tracking(data) {
    const rows=data.followup.tracking,chosen=data.selection;
    return `<section id="tracking"><h2>가격점수 상위 100개 추적</h2>
      <p>12월 14일 선정한 서울 ${chosen.region_counts['11']}개, 경기 ${chosen.region_counts['41']}개, 인천 ${chosen.region_counts['28']}개를 계속 같은 분모로 추적합니다. 31일과 61일은 확인 시점을 정하는 가정입니다. 실제 신고 시차는 미확인입니다.</p>
      ${table('계약일 관측 창과 공시 시차별 최초 검토일',['기간','관측 종료','31일 가정','61일 가정','관측 / 선정','관측률','초과상승 적중률'],rows.filter(r=>r.lag_days===31).map(r=>[
      r.months+'개월',r.end,r.earliest_review,rows.find(s=>s.months===r.months&&s.lag_days===61).earliest_review,
      r.observed+' / '+r.selected,pct(r.observation_pct,1),r.status==='not_mature'?'관측 전':pct(r.hit_pct)]))}
      <p>관측률 = 결과를 확인한 수 ÷ 선정 수. 적중률 = 비교단지보다 많이 오른 수 ÷ 결과를 확인한 수. 관측된 결과가 없으면 적중률은 계산하지 않습니다.</p>
      <details><summary>비교단지와 결과 가격 결정 방법</summary><p>선정 다음 날부터 각 기간 종료일까지 마지막 90일의 동일 단지·전용면적 거래가 3건 이상이어야 합니다. 진입 가격과 결과 가격은 각각 해당 창의 중앙값입니다. 비교군은 선정 시점 기본 조건을 충족한 같은 구·15㎡ 구간에서 본인 단지를 뺀 최소 5개 단지입니다. 단지별 로그 변화 중앙값을 구하고, 그 중앙값을 초과한 경우만 적중으로 셉니다. 직거래·해제는 제외합니다.</p></details>
      <p><a href="index.html?tracked=1">추적 중인 100개 보기</a>　<a href="https://github.com/jaesung0804/turbo-potato/releases/tag/estate-quantiles-20261214-v1">고정 후보와 층별 예측 원장</a></p></section>`;
  }
  function floors(d) {
    const ledger=d.ledger,a=d.interval.coverage['2026-11'],r=d.cancellations;
    return `<h2>층별 예측과 인천</h2>
      <p>10월 31일까지 실제 거래에서 확인한 같은 면적·층 ${fmt(ledger.observed_floor_keys)}개 중 ${fmt(ledger.floor_keys)}개에 가격 범위를 산출했습니다. 12월 14일 23시 47분에 고정했습니다. <b>12월 15~31일 계약</b>부터 사전 예측으로 대조합니다. 31일 시차 가정의 첫 점검일은 ${esc(d.followup.forecasts.first_review)}입니다.</p>
      ${table('12월 원장과 별도 11월 소급 검증',['지역','12월 층별 예측','11월 일치 / 적격','소급 연결률','대표층 일치','추가 층 일치'],order.slice(0,3).map(k=>[regions[k],fmt(ledger.regions[k].floors),fmt(a[k].matched)+' / '+fmt(a[k].eligible),pct(100*a[k].matched/a[k].eligible),fmt(a[k].representative?.n??0),fmt(a[k].additional?.n??0)]))}
      <p>11월 소급 검증은 12월 14일 수집본의 15,022건 중 11,841건이 연결됐습니다. 기존 11월 월초 고정 평가는 11월 30일에 확인한 10,602건 중 4,431건입니다. 수집 시점과 표본이 달라 두 연결률의 차이를 개선 폭으로 쓰지 않습니다.</p>
      <details><summary>11월 대표층과 추가 층의 오차, 미연결 사유</summary>
      ${table('소급 연결한 거래의 평균절대오차와 미연결 건수',['지역','대표층 오차(만원)','추가 층 오차(만원)','주소·면적 미확정','평형 이력 없음','해당 층 미관측','기준가 없음'],order.slice(0,3).map(k=>[regions[k],fmt(a[k].representative?.mae),fmt(a[k].additional?.mae),...['unresolved','no_prior_type','floor_unseen','no_anchor'].map(t=>fmt(a[k].reasons[t]))]))}
      <p>대표층은 당시 이력으로 재구성했습니다. 추가 층과 대표층은 거래 구성이 달라 오차 차이가 모형의 개선 폭을 뜻하지 않습니다.</p></details>
      <details><summary>신고 후 해제 표시의 변화</summary>
      <p>8~9월 계약을 10월 8일과 12월 14일에 수집한 자료에서 대조했습니다. 구·동·지번·단지·면적·층·계약일·금액·거래유형·건축연도가 각각 한 건씩 일치한 ${fmt(r.common_unique)}건 중 ${fmt(r.newly_marked)}건에서 해제 표시가 새로 확인됐습니다.</p>
      <p>공개 거래의 고유 식별자와 신고 시각은 미확인입니다. 중복 ${fmt(r.ambiguous_keys)}개 조합, 지번 등 누락, 한쪽에만 있는 기록은 개별 해제로 세지 않았습니다. 이 집계는 과거 두 수집본의 차이이며 12월 예측 성과는 관측 전입니다.</p></details>`;
  }

  function interval(d) {
    const groups=d.interval.comparison;
    const names={all:'전체',region_id:'지역',band:'P50',history:'최근 입력',month:'계약월',
      match_group:'대표층 구분',cell:'교차 조건',...regions,zero:'0건','1to2':'1~2건','3plus':'3건 이상',
      lt6:'6억 미만','6to9':'6억 이상 9억 미만','9to12':'9억 이상 12억 미만',ge12:'12억 이상',
      representative:'대표층 일치',additional:'추가 층'};
    return `<section id="interval"><h2>가격 범위 보정 실험</h2>
      <p>7~8월 ${fmt(d.interval.calibrated.n)}건으로 지역·P50 가격대·거래 수에 따라 하단과 상단을 따로 보정했습니다. 100건 미만이면 상위 집단의 보정값을 씁니다. 10~12월의 같은 거래에서 두 구간을 비교합니다. 12월은 잠정 자료입니다.</p>
      <label for="interval-group">비교할 조건</label>
      <select id="interval-group">${Object.keys(groups).map(key=>`<option value="${esc(key)}">${esc(key.split('/').map(t=>Object.hasOwn(names,t)?names[t]:t).join(' / '))}</option>`).join('')}</select>
      <div id="interval-view" aria-live="polite"></div>
      <p>예측 폭 비율 U = (P90 − P10) ÷ P50. P10 미만과 P90 초과는 각각 10%, 포함률은 80%가 목표입니다. 구간이 넓어지면 포함률도 증가할 수 있어 폭과 분위수 손실을 함께 봅니다.</p>
      <p>전체 양쪽 꼬리 손실은 감소했지만 12월 P90 손실은 634.88만원에서 636.88만원으로 늘었습니다. 기존 운영 구간을 유지하고 다음 미사용 기간으로 검증합니다. P50과 점수는 바뀌지 않습니다.</p></section>`;
  }
  function drawInterval(d){
    const control=document.querySelector('#interval-group');
    if(!control)return;
    function render(){
      const pair=d.interval.comparison[control.value];
      const beforeAfter=(title,attr,suffix,d=2)=>[title,...[pair.base,pair.candidate].map(x=>fmt(attr(x),d)+suffix)];
      document.querySelector('#interval-view').innerHTML=table('같은 거래의 소급 진단',['지표','기존 구간','보정 후보'],[
        beforeAfter('비교 거래',x=>x.n,'건',0), beforeAfter('P10 미만',x=>x.below,'%'),
        beforeAfter('P90 초과',x=>x.above,'%'),beforeAfter('구간 포함률',x=>x.coverage,'%'),
        beforeAfter('평균 폭',x=>x.width,'만원',0),beforeAfter('U 중앙값',x=>x.u_median*100,'%'),
        beforeAfter('P50 평균절대오차',x=>x.mae,'만원',0),
        ...['P10','P50','P90'].map((level,i)=>beforeAfter(level+' 분위수 손실',x=>x.pinball[i],'만원'))]);
    }
    control.onchange=render;render();
  }
  function potential(d,compact=false) {
    const p=d.potential,c=p.current;
    const title=`<h2>이전 서울·광명 공개본의 공시 시차 비교</h2>
      <p>서울 25개 구와 광명, 3~20층에서 비교합니다. 12월 1일 순위 상위 10% 중 <b>${fmt(c.both)} / ${fmt(c.top)}개(${pct(c.retained_pct,1)})</b>가 61일 가정에서도 상위에 남았습니다. ${c.not_top}개는 순위 밖이고 ${c.ineligible}개는 대안 조건 미충족입니다.</p>
      <p>이 수치는 순위 유지율입니다. ${esc(c.outcome_start)} ~ ${esc(c.outcome_end)}에 같은 면적 거래가 3건 이상 있어야 결과를 계산합니다. 현재 결과 관측은 0건으로 적중률은 미산출입니다. 첫 검토일은 기본 가정에서 ${esc(c.label_maturity)}, 61일 가정에서 ${esc(c.alternate_maturity)}입니다.</p>`;
    if(compact)return title+'<a href="potential-validation.html#lag-study">두 시차에서 모델과 단순 기준선 비교</a>';
    const methods=[['v2','당시 v2'],['volume','180일 거래량'],['low_relative_price','낮은 상대가격']];
    const scenarios=[['historical_policy','당시 제도 가정'],['uniform61','61일 가정']];
    const byLag=scenarios.flatMap(([s,label])=>methods.map(([k,method])=>{
      const v=p.results[s].epoch_means[k];return [label,method,fmt(v.spearman,3),pct(v.observation_pct),pct(v.hit_pct)];
    }));
    return `<section id="lag-study">${title}
      ${table('과거 판단일 7개의 단순 평균, 상위 10%의 관측률과 적중률',['공시 시차','선정 기준','순위상관','결과 관측률','초과상승 적중률'],byLag)}
      <p>2021년 7월부터 2024년 7월까지 반기별로 당시 성과를 확인할 수 있는 자료만 학습에 썼습니다. 각 기준선은 같은 날의 적격 평형에서 고릅니다. 61일 가정에서는 거래량 기준선이 모델보다 적중률과 관측률 모두 높았습니다.</p>
      ${table('초과상승을 0으로 둔 기준선과 비교',['시차','v2 로그 평균절대오차','0 기준선'],scenarios.map(([s,label])=>[label,fmt(p.results[s].v2_mae_log,5),fmt(p.results[s].zero_mae_log,5)]))}
      <details><summary>판단일별 상위 집단과 관측 분모</summary>
      <p>같은 구·15㎡ 구간에서 자기 단지를 제외한 5개 이상 단지의 중앙 로그 변화를 넘으면 적중입니다. 관측 분모에는 미관측 사례를 남기고, 적중률에는 관측 사례만 사용합니다.</p>
      ${table('공시 시차별 상위권 교집합과 한쪽에만 든 집단',['판단일','집단과 결과 기준','관측 / 선정','적중률','단지별 중앙 초과'],p.lag_comparison.flatMap(r=>[
        ['both_primary','양쪽 상위, 기본'],['both_alternate','양쪽 상위, 61일'],['primary_only','기본만 상위'],['alternate_only','61일만 상위']
      ].map(([k,label])=>[r.origin,label,fmt(r[k].observed)+' / '+fmt(r[k].selected),pct(r[k].hit_pct),pct(r[k].balanced_excess_pct)])))}
      <p>평형 수가 많은 단지의 영향을 줄이기 위해 단지별 중앙값의 중앙값을 표시합니다. 관측 단지 20개 미만은 이 수치를 보류합니다.</p></details>
      </section>`;
  }
  async function init(){
    const response=await fetch('data/dashboard_manifest.json',{cache:'no-cache'});
    if(!response.ok)throw Error('공개 명세 응답 실패');
    const m=await response.json();
    const params=new URLSearchParams(location.search);
    if(!m.audit||box.dataset.audit==='candidate'&&(params.get('modelEdition')==='previous'||
       (m.potential_release&&params.get('asof')!=='published'))){
      box.hidden=true;return;
    }
    const d=await DashboardData.compressed(m.audit);
    if(d.as_of!==m.collection.cutoff||d.ledger.source_sha256!==m.collection.sha256||
       d.potential.publication_sha256!==(m.potential_release?m.monthly_results.applied_refs.potential:m.potential).sha256)throw Error('자료 기준일 불일치');
    const mode=box.dataset.audit;
    const link=`<p><a download href="${esc(m.audit.url)}">검증 집계 내려받기 (JSON.GZ)</a></p>`;
    if(mode==='research')box.innerHTML=scope(d,m)+tracking(d)+floors(d)+
      '<p><a href="quantile-validation.html#interval">거래 수·지역·가격대별 구간 보정 비교</a></p>'+potential(d,true)+link;
    if(mode==='interval')box.innerHTML=floors(d)+interval(d)+link;
    if(mode==='potential')box.innerHTML=potential(d)+link;
    if(mode==='candidate')box.innerHTML=`<details><summary>상위 10%의 공시 시차별 유지율 ${pct(d.potential.current.retained_pct,1)} · 과거 검증 보기</summary>${potential(d,true)}</details>`;
    if(mode==='guide')box.innerHTML=scope(d,m)+
      '<h3>같은 전용면적의 매물 비교</h3><p>단지 상세에서 층별 원장을 열고 기준층을 고르세요. 전용면적이 같고 같은 지상·지하 구분에서 2층 이내인 매물만 비교합니다. U는 (P90 − P10) ÷ P50, 호가 할인율은 (P50 − 확인된 실제 호가) ÷ P50입니다. 임장 엑셀의 전용별 호가 시트에 같은 조건이 적용됩니다.</p><p><a href="research.html#tracking">3·6·12·24개월별 초과상승 적중률과 결과 관측률</a></p>';
    drawInterval(d);box.dataset.ready='true';
    const anchor=location.hash.slice(1);
    if(anchor&&box.contains(document.getElementById(anchor)))document.getElementById(anchor).scrollIntoView();
  }
  init().catch(()=>{box.dataset.ready='error';box.textContent='검증 집계를 불러오지 못했습니다. 페이지를 다시 열어 주세요.';});
})();
