/* User-confirmed asks live only in this document. No persistence, network submission or URL parameters. */
const EstateAsks = (() => {
  const drafts = new Map();
  let loading, loadedHash;
  const keyOf = item => item.region.code+'|'+item.building.key;
  const areaOf = item => Number(item.building.key.match(/\|\s*(\d+(?:\.\d+)?)㎡$/)?.[1]) || null;
  const today = () => new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul'}).format(new Date());
  const positive = n => Number.isFinite(n) && n>0;
  const percentage = x => Number.isFinite(x) ? (100*x).toFixed(2)+'%' : '미산출';
  const price = n => Number.isFinite(n) ? n.toLocaleString('ko-KR')+'만원' : '미산출';
  const serial = date => Date.parse(date+'T00:00:00Z')/86400000 + 25569;
  function validDate(date, limit=today()) {
    return /^\d{4}-\d\d-\d\d$/.test(date) && date>='1900-03-01' && date<=limit &&
      Number.isFinite(serial(date)) && new Date(date+'T00:00:00Z').toISOString().slice(0,10)===date;
  }
  function reference(item, rec) {
    const v=rec?.current_valuation,p=v?.quantiles?.prices_billion;
    const result={area:areaOf(item),floor:v?.floor??null,kind:v?.vintage==='mid_month_extension'?'대표층 추가 산출':'대표층'};
    if(v?.status==='available' && positive(p?.p10) && p.p10<=p.p50 && p.p50<=p.p90 && p.p50===v.price_billion) {
      for(const k of ['p10','p50','p90']) result[k]=Math.round(p[k]*10000);
    }
    return result;
  }
  function review(ref, d, limit=today()) {
    if(!positive(ref?.p50)||!positive(ref.area)||!Number.isFinite(ref.floor)||ref.floor===0)return '기준층 또는 기준가 미확인';
    if(!d?.confirmed)return '같은 단지 확인 필요';
    if(!positive(d.area)||d.area!==ref.area)return '전용면적 확인 필요';
    if(!Number.isInteger(d.floor)||d.floor===0||Math.abs(d.floor-ref.floor)>2||Math.sign(d.floor)!==Math.sign(ref.floor))return '층 확인 필요';
    if(!positive(d.ask)||!Number.isSafeInteger(d.ask))return '호가 확인 필요';
    if(!validDate(d.date,limit))return '확인일 필요';
    if(!d.source?.trim())return '출처 필요';
    return '비교 가능';
  }
  function discount(ref,d,limit) {
    return review(ref,d,limit)==='비교 가능' ? (ref.p50-d.ask)/ref.p50 : null;
  }
  function gap(rec) {
    const c=rec?.valuation_comparison, past=c?.change;
    if(!past)return '<p class="score-note">직전 공개본과 같은 전용면적의 가격 차이를 대조할 표본이 부족합니다.</p>';
    const delta=x=>(100*x).toFixed(2);
    return `<p class="score-note">직전 점수 ${past.old_score} → ${c.score}점 · 3건 조건 ${past.evidence_before?'충족':'미달'} → ${past.evidence_after?'충족':'미달'}</p>
      <p class="score-note">로그 가격 차이 변화(×100) ${delta(past.log_gap)} = 기준가 변화 ${delta(past.log_neutral)} − 거래 중앙가 변화 ${delta(past.log_comparison)}. 거래 층과 표본 구성이 바뀔 수 있습니다.</p>`;
  }
  function html(item,rec,manifest) {
    const ref=reference(item,rec), rank=rec?.valuation_comparison?.tracked_rank;
    if(!ref.p50)return '';
    const u=percentage((ref.p90-ref.p10)/ref.p50);
    const detail=manifest.selected_model_edition==='previous'?'이전 공개본':ref.kind==='대표층 추가 산출'?'12월 14일 추가 산출':'12월 1일 월초 기준';
    return `<aside class="unit-method">
      <strong>예측 폭 비율 U ${u}</strong> <span>${detail} · (P90 − P10) ÷ P50</span>
      <p>값이 클수록 중앙 가격에 비해 범위가 넓습니다. 단일 매물의 신뢰 확률을 뜻하지 않습니다.</p>
      ${rank?`<a href="research.html#tracking">12월 14일 추적 후보 ${rank}위 · 성과 관측 전</a>`:''}
      ${manifest.audit?gap(rec):''}
    </aside>
    <details id="unit-ask" class="unit-ask">
      <summary>같은 전용면적의 실제 매물 호가 비교</summary>
      <p>전용 ${ref.area??'미상'}㎡, 대표 ${ref.floor??'미확인'}층과 같은 지상·지하 구분에서 층 차이가 2 이내인 매물을 비교합니다. 공급평형대 최저가는 사용하지 않습니다.</p>
      ${manifest.floor_predictions?'<button type="button" id="lookup-floor">실제 층별 기준가 불러오기</button><label id="floor-label" hidden>기준층 선택<select id="ledger-floor"></select></label>':''}
      <p id="floor-reference"></p>
      <div class="ask-grid">
       <label>매물 전용면적(㎡)<input type="number" min="0" step="any" name="area" inputmode="decimal"></label>
       <label>매물 층<input type="number" step="1" name="floor"></label>
       <label>실제 호가(만원)<input type="number" step="1" min="1" name="ask" inputmode="numeric"></label>
       <label>확인일(한국시간)<input type="date" max="${today()}" name="date"></label>
       <label>호가 출처<input type="text" maxlength="120" placeholder="확인한 매물 또는 중개업소" name="source"></label>
       <label class="ask-confirm"><input type="checkbox" name="confirmed">같은 단지의 실제 매물을 확인함</label>
      </div>
      <output aria-live="polite" id="ask-result"></output>
      <p>호가 할인율 = (P50 − 실제 호가) ÷ P50. 양수는 기준가보다 낮은 호가입니다. 입력값은 현재 페이지와 내려받은 엑셀에만 남고, 새로고침하면 사라집니다.</p>
      <button type="button" id="clear-ask">이 평형 입력 지우기</button>
    </details>`;
  }
  async function floors(item,ref,asset) {
    if(!loading||loadedHash!==asset.sha256) {
      loadedHash=asset.sha256;
      loading=DashboardData.compressed(asset).catch(e=>{loading=null;throw e;});
    }
    const data=await loading;
    if(data.schema_version!==1||data.fields.join(',')!=='gu,key,floor,p10,p50,p90,n90')throw Error('예측 원장 형식 오류');
    const district=item.region.code.slice(0,5);
    return data.rows.filter(r=>r[0]===district&&r[1]===item.building.key)
      .map(([, ,floor,p10,p50,p90,n90])=>({area:ref.area, floor,p10,p50,p90,n90,kind:'12월 14일 층별 원장'}))
      .sort((a,b)=>a.floor-b.floor);
  }
  function bind(item,rec,manifest) {
    const node=document.getElementById('unit-ask');
    if(!node)return;
    const key=keyOf(item),initial=reference(item,rec);
    const form=[...node.querySelectorAll('input')],label=node.querySelector('#floor-reference');
    const button=node.querySelector('#lookup-floor'),options=node.querySelector('#ledger-floor');
    const output=node.querySelector('#ask-result');
    let ref=drafts.get(key)?.ref??initial, refs=[];
    function display(save) {
      const draft={ref};
      for(const input of form)draft[input.name]=input.type==='checkbox'?input.checked:input.type==='number'?(input.value===''?null:Number(input.value)):input.value;
      if(save)drafts.set(key,draft);
      label.textContent=`${ref.kind} ${ref.floor??'미확인'}층 · P50 ${price(ref.p50)} · 범위 ${price(ref.p10)} ~ ${price(ref.p90)} · U ${percentage((ref.p90-ref.p10)/ref.p50)}`;
      const d=discount(ref,draft);
      output.textContent=d===null?'비교 보류 · '+review(ref,draft):'호가 할인율 '+percentage(d)+' · '+price(Math.abs(ref.p50-draft.ask))+(d>0?' 낮음':d<0?' 높음':' 차이');
    }
    for(const input of form){
      const value=drafts.get(key)?.[input.name];
      if(input.type==='checkbox')input.checked=!!value;else input.value=value??'';
      input.addEventListener('input',()=>display(true));
    }
    node.querySelector('#clear-ask').onclick=()=>{
      for(const i of form){i.value='';i.checked=false;}
      drafts.delete(key);ref=initial;if(options)options.selectedIndex=0;display(false);
    };
    if(button)button.onclick=async()=>{
      button.disabled=true;button.textContent='첫 조회 시 층별 원장을 내려받습니다…';
      try{
        refs=[initial,...await floors(item,initial,manifest.floor_predictions)];
        if(!node.isConnected)return;
        options.replaceChildren(...refs.map((r,i)=>new Option(`${r.kind} · ${r.floor??'미확인'}층 · ${price(r.p50)}`,String(i))));
        options.selectedIndex=Math.max(0,refs.findIndex(r=>r.kind===ref.kind&&r.floor===ref.floor));
        options.onchange=()=>{ref=refs[options.selectedIndex];display(true);};
        if(refs.length===1)button.textContent='이 면적의 관측 층이 없습니다.';
        else {button.hidden=true;node.querySelector('#floor-label').hidden=false;}
      }catch(e){button.textContent='층별 원장 조회 실패 · 다시 시도';button.disabled=false;}
    };
    display(false);
  }

  function augment(sheets,items,recFor,manifest,profile) {
    const cols=[
      ['단지와 지번',42,7],['기준 전용(㎡)',17],['기준층',11],['P10(만원)',15,11],['P50(만원)',15,11],['P90(만원)',15,11],
      ['예측 폭 비율 U',17,8],['같은 단지(확인)',17,9],['매물 전용(㎡)',17,9],['매물 층',12,9],
      ['실제 호가(만원)',17,9],['호가 확인일',18,10],['호가 출처',32,9],['비교 조건',28],['호가 할인율',17,8],
      ['모델 기준',23],['시설 대조',28],['초등학교 직선(m)',21],['학교명',23,7],['지하철 도보 구간',20],
      ['버스 도보 구간',19],['주차(대)',13],['주차 근거',22],['500m 편의점',15],['500m 슈퍼마켓',17],
      ['500m 약국',14],['500m 내과/소아과 의원',23],['공급평형대 연결 상태',30],['공급 평형대(20/30/40)',23,9],['같은 매물(확인)',18,9],
      ['임장 비교 번호',16],['단지 대표 전용(㎡)',22],['선택 평형 최저(만원)',23,11]
    ].map(([label,width,style=0])=>({label,width,style}));
    const limit=today();
    const byComplex=new Map();
    const main=sheets[0].rows,headers=sheets[0].columns.map(col=>col.label);
    const representative=headers.indexOf('모델 비교 전용(㎡)'),parkingColumn=headers.indexOf('주차대수');
    if(headers[0]!=='번호'||headers[1]!=='이름'||representative<0||parkingColumn<0||
       ![20,30,40].every(n=>headers.includes(n+'평대 호가')))throw Error('임장표 머리글을 확인하세요.');
    for(const item of items){
      const key=EstateExport.key(item);
      if(!byComplex.has(key)){
        const row=main[byComplex.size];
        if(!row||row[1]!==item.building.building_name)throw Error('임장 단지 번호가 일치하지 않습니다.');
        byComplex.set(key,row);
        // Original grouped sheet. Keep any verified personal observation and
        // distinguish a sourced count from an unverified spaces-per-unit ratio.
        if(!row[parkingColumn]&&item.building.parking_spaces)row[parkingColumn]=item.building.parking_spaces;
      }
    }
    if(byComplex.size!==main.length)throw Error('임장 단지 수가 일치하지 않습니다.');
    const rows=items.map((item,i)=>{
      const b=item.building, rec=recFor(item),d=drafts.get(keyOf(item));
      const ref=d?.ref??reference(item,rec),n=i+2,places=b.places_500m;
      const mainRow=byComplex.get(EstateExport.key(item));
      // The bucket minimum alone never supplies an exact-area ask. Require the
      // exact price, the selected representative area and manual listing identity.
      const bucket=`IF(OR(AC${n}=20,AC${n}=30,AC${n}=40),IFERROR(ROUND(VLOOKUP(AE${n},'임장 비교'!$A$2:$AZ$${main.length+1},MATCH(AC${n}&"평대 호가",'임장 비교'!$A$1:$AZ$1,0),FALSE)*10000,0),""),"")`;
      const link=`IF(COUNTA(AC${n}:AD${n})=0,"별도 매물 비교",IF(OR(COUNT(AF${n})=0,B${n}<>AF${n}),"대표 전용면적 불일치",IF(OR(COUNT(AG${n})=0,AG${n}<=0),"평형대 최저가 미확인",IF(AD${n}<>"확인","같은 매물 확인 필요",IF(AG${n}<>K${n},"최저가 불일치","동일 매물 확인")))))`;
      const status=`IF(OR(COUNT(B${n},C${n},E${n})<3,B${n}<=0,C${n}=0,E${n}<=0),"기준층 또는 기준가 미확인",IF(H${n}<>"확인","같은 단지 확인 필요",IF(OR(COUNT(I${n})=0,I${n}<>B${n}),"전용면적 확인 필요",IF(COUNT(J${n})=0,"층 확인 필요",IF(OR(INT(J${n})<>J${n},J${n}*C${n}<=0,ABS(J${n}-C${n})>2),"층 확인 필요",IF(COUNT(K${n})=0,"호가 확인 필요",IF(OR(K${n}<=0,INT(K${n})<>K${n}),"호가 확인 필요",IF(COUNT(L${n})=0,"확인일 필요",IF(OR(L${n}<61,L${n}>TODAY(),INT(L${n})<>L${n}),"확인일 필요",IF(LEN(TRIM(M${n}))=0,"출처 필요",IF(OR(AB${n}="별도 매물 비교",AB${n}="동일 매물 확인"),"비교 가능",AB${n})))))))))))`;
      const u=positive(ref.p50)?(ref.p90-ref.p10)/ref.p50:null;
      return [item.region.sido_name+' '+(b.complex_key??b.key),ref.area,ref.floor,ref.p10,ref.p50,ref.p90,
        {formula:`IF(AND(COUNT(D${n}:F${n})=3,D${n}>0,D${n}<=E${n},E${n}<=F${n}),(F${n}-D${n})/E${n},"")`,result:u},
        d?.confirmed?'확인':null,d?.area,d?.floor,d?.ask,validDate(d?.date,limit)?serial(d.date):null,d?.source,
        {formula:status,textResult:review(ref,d,limit)},
        {formula:`IF(N${n}="비교 가능",(E${n}-K${n})/E${n},"")`,result:discount(ref,d,limit)},
        ref.p50?ref.kind:'미산출',b.access_status==='parcel_name_year'?'지번, 단지명, 승인연도':'미확인',
        b.nearest_elementary_m,b.nearest_elementary_name,b.subway_band,b.bus_band,b.parking_spaces,
        parkingLabel(b),places?.convenience,places?.market,places?.pharmacy,places?.clinic,
        {formula:link,textResult:'별도 매물 비교'},null,null,mainRow[0],mainRow[representative],{formula:bucket,result:null}];
    });
    const notes=sheets[1].rows;
    const note=notes.find(r=>r[0]==='자료 마감일');if(note)note[0]='실거래 통계 마감일';
    const school=notes.find(r=>r[0]==='초교근접');
    if(school)school[1]='단지 기준점에서 운영 초등학교까지 직선거리 500m 이내는 O, 초과는 X입니다. 위치가 확인되지 않으면 공란입니다. 배정학교나 실제 통학로는 따로 확인하세요.';
    const cmp=manifest.model?.recent_price_comparison,update=manifest.monthly_results;
    const isOld=manifest.selected_model_edition==='previous';
    notes.push(['모델 입력 마감일',manifest.model?.nowcast?.inference_source?.input_cutoff??'미확인'],
      ['모델 판단일',update?.origin??'미확인'],['비교 거래 기간',cmp?cmp.window_start+' ~ '+cmp.window_end:'미확인'],
      ['실거래 수집일(한국시간)',isOld?update?.published_as_of:manifest.collection?.cutoff??'미확인'],
      ['가격 산출 시점',isOld?'이전 월초 공개 가격':'12월 1일 기준 가격을 유지하고 추가 평형과 층별 가격은 12월 14일에 따로 산출했습니다.'],
      ['매물 호가 입력','전용별 호가 시트 H열에 확인을 입력하고 I~M열에 실제 전용면적, 층, 만원 단위 호가, 확인일과 출처를 기록하세요.'],
      ['비교 기준','전용면적이 정확히 같고 같은 지상 또는 지하에서 기준층과 2층 이내여야 비교합니다. 공급평형대별 최저가는 같은 매물인지 확인 전까지 비교하지 않습니다.'],
      ['평형대 최저가 연결','직접 확인한 별도 매물은 AC·AD를 비워 두세요. 임장 비교 시트의 20·30·40평대 최저가와 연결하려면 AC에 20, 30, 40 중 하나를, AD에 같은 매물임을 확인한 경우에만 확인을 입력하세요. 임장 비교 번호를 유지하세요.'],
      ['평형대 연결 조건','단지의 최고점 전용면적(AF)과 기준 전용면적(B)이 같고, 해당 공급평형대 최저가(AG)와 실제 호가(K)가 같아야 합니다. 확인 전에는 할인율을 계산하지 않습니다.'],
      ['주차 근거','임장 비교의 주차대수는 개인 확인 자료가 우선이며, 빈 칸에 공개 대조 결과를 표시합니다. 전용별 호가 시트의 V·W에서 공개 수치와 출처를 확인하세요.'],
      ['호가 할인율','(P50 − 실제 호가) ÷ P50. 확인 조건을 충족하기 전에는 비워 둡니다.'],['예측 폭 비율 U','(P90 − P10) ÷ P50. 값이 클수록 기준가에 비해 예측 범위가 넓습니다.'],
      ['교통 확인','통근 경로는 해당 단지 출발, 동일 목적지, 평일 08시 대중교통, 확인일과 경로 링크가 갖춰진 개인 기록에 한합니다. 직접 걸은 시간과는 다릅니다.'],
      ['주변 정보',isOld?'이전 공개본의 표시용 자료입니다.':'단지 기준점 2024년 10월, 초등학교 2026년 3월 20일, 상가 2026년 3월. 직선거리 기준이며 배정이나 실제 도보 시간을 뜻하지 않습니다. K-apt 시간 구간은 기준일 미상입니다.']);
    sheets.push({name:'전용별 호가',columns:cols,freeze:2,rows});
    return sheets;
  }
  function parkingLabel(b) {
    return ({two_sources:'두 자료 일치',master:'2024년 10월 단지',kapt:'K-apt 기준일 미상',
      conflicting_total:'합계 불일치',conflicting_sources:'두 자료 불일치'})[b.parking_status]??'미확인';
  }
  function access(b){
    if(b.access_status!=='parcel_name_year')return '주소와 승인연도를 함께 대조하지 못해 주변 정보 표시를 보류했습니다.';
    const p=b.places_500m;
    return ['단지 기준점 2024.10', '주차 '+(b.parking_spaces?b.parking_spaces.toLocaleString('ko-KR')+'대 ':'')+'('+parkingLabel(b)+')',
      b.bus_band?'버스 정류장 '+b.bus_band:null, p?`직선 500m 이내 편의점 ${p.convenience}, 슈퍼마켓 ${p.market}, 약국 ${p.pharmacy}, 내과·소아과 의원 ${p.clinic}개(2026.03)`:null,
      '초등학교는 운영 학교까지 직선거리(2026.03.20)이며 배정과 통학로는 별도 확인이 필요합니다. K-apt 도보 구간은 자료일 미상으로 실측 전입니다.'].filter(Boolean).join(' · ');
  }
  function verifiedProfile(profile,items,lookup) {
    const todayKst=today(),routes={},facts={};
    for(const item of items){
      const k=lookup.key(item);
      if(routes[k])continue;
      routes[k]={};
      for(const {id} of profile.destinations){
        const r=lookup.route(profile,item,id);
        if(r&&typeof r.observed_at==='string'&&validDate(r.observed_at.slice(0,10),todayKst)&&typeof r.source_url==='string'
          &&/^https:\/\/(?:m\.)?map\.naver\.com\/p\/directions\//.test(r.source_url)
          &&Number.isFinite(r.minutes)&&r.minutes>0&&r.minutes<1440&&(r.origin_key===undefined||r.origin_key===k))routes[k][id]=r;
      }
      const f=profile.facts[k];
      if(f && typeof f.observed_at==='string' && validDate(f.observed_at.slice(0,10),todayKst))facts[k]=f;
    }
    return {...profile,routes,facts};
  }
  return {html,bind,access,augment,reference,review,discount,validDate,verifiedProfile};
})();
