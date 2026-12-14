/* Only public search controls enter the URL. Never encode a manual price or destination. */
const ListingRoute = (() => {
  const tabs=['ai','all','hot','cold'];
  const single={minPriceBillion:'min-price-input',maxPriceBillion:'price-input',
    minHouseholds:'households-input',minTradeCount:'trade-count-input',minReviewScore:'review-score-min-input'};
  let mounted=false,restoring=false,revision=0;
  function switchTab(tab) {
    state.activeTab=tabs.includes(tab)?tab:'ai';
    for(const item of document.querySelectorAll('[data-market-tab]')){
      const on=item.dataset.marketTab===state.activeTab;
      item.classList.toggle('active',on);
      item.setAttribute('aria-selected',String(on));item.tabIndex=on?0:-1;
    }
    for(const panel of document.querySelectorAll('[data-market-panel]')){
      panel.hidden=panel.dataset.marketPanel!==state.activeTab;
      panel.classList.toggle('active',!panel.hidden);
    }
  }
  function activate(tab) {
    if(restoring||!mounted)return;
    switchTab(tab);renderAiRecommendations();renderAssetLists();save(true);
  }
  function save(push=false) {
    if(!mounted||restoring||state.loading)return;
    const url=new URL(location.href),p=url.searchParams;
    const set=(k,v,def='')=>{ if(v==null||v===def)p.delete(k);else p.set(k,v); };
    set('tab',state.activeTab,'ai');set('view',document.body.dataset.workspaceView,'list');
    set('year',state.year,state.dataStore.manifest.default_year);set('metric',state.metric,'ai_score');
    for(const f of Object.values(multiFilterFields)){
      p.delete(f);for(const v of state[f])p.append(f,v);
    }
    for(const f of Object.keys(single))set(f,state[f]);
    set('school',state.elementary500mOnly?'1':'');set('walk',state.subwayWalkMinutes,'all');
    set('evidence',state.recentEvidenceOnly?'':'all');set('tracked',state.trackedOnly?'1':'');
    const external=p.has('district')&&p.get('search')===state.search;
    if(!external){p.delete('search');p.delete('district');}
    set('q',external?'':state.search);
    set('unit',state.selectedTypeId);
    set('page',ResultPages.current(state.activeTab+'-list'),1);
    if(url.href!==location.href)history[push?'pushState':'replaceState'](null,'',url);
  }
  const control=id=>document.getElementById(id);
  function choice(id,v,fallback){
    const select=control(id);
    select.value=[...select.options].some(o=>o.value===v)?v:fallback;
    return select.value;
  }
  async function restore(initial=false) {
    const token=++revision,params=new URLSearchParams(location.search);
    restoring=true;clearTimeout(state.searchTimer);
    try{
      const year=choice('year-select',params.get('year'),state.dataStore.manifest.default_year);
      if(year!==state.year||state.loading){
        state.loading=true;
        if(!await state.dataStore.loadPeriod(year)||token!==revision)return;
        state.year=year;state.loading=false;populateSubwayLineSelect();
      }
      state.metric=choice('metric-select',params.get('metric'),'ai_score');
      state.subwayWalkMinutes=choice('subway-walk-select',params.get('walk'),'all');
      for(const [id,f] of Object.entries(multiFilterFields)){
        if(id==='gu-select')populateGuSelect();
        if(id==='dong-select')populateDongSelect();
        state[f]=FilterSelect.set(id,params.getAll(f));
      }
      for(const [field,id] of Object.entries(single)){
        const val=params.get(field),n=val?Number(val):NaN;
        state[field]=Number.isFinite(n)&&n>=0?(field==='minReviewScore'?Math.min(100,n):n):null;
        control(id).value=state[field]??'';
      }
      state.elementary500mOnly=params.get('school')==='1';setElementaryFilterChecked(state.elementary500mOnly);
      const direct=params.get('search');
      state.search=(direct||params.get('q')||'').slice(0,500);
      state.recentEvidenceOnly=!direct&&params.get('evidence')!=='all';
      state.trackedOnly=params.get('tracked')==='1'&&state.year===state.recommendations.target_year&&!!state.dataStore.manifest.audit;
      control('search-input').value=state.search;
      const view=params.get('view')==='map'?'map':'list';document.body.dataset.workspaceView=view;
      for(const b of document.querySelectorAll('[data-workspace-view]'))b.setAttribute('aria-pressed',String(b.dataset.workspaceView===view));
      switchTab(params.get('tab'));
      ResultPages.reset();
      ResultPages.set(state.activeTab+'-list',Number(params.get('page'))||1);
      state.selectedTypeId=null;state.selectedGroupId=null;
      control('linked-home-state').textContent='';
      const unit=params.get('unit');
      if(unit || (direct&&params.has('district'))){
        const exact=typeItems().filter(({region:r,building:b})=>unit?
          typeId(r,b)===unit:(r.gu_code===params.get('district')&&b.key===direct));
        if(exact.length===1){
          const {region:r,building:b}=exact[0];
          state.selectedGroupId=groupId(r,b);state.selectedTypeId=typeId(r,b);
        }else control('linked-home-state').textContent='현재 연도와 조건에서 같은 주소와 전용면적의 모델 자료를 확인하지 못했습니다.';
      }
      if(state.metric==='yoy_rate')await ensureHistory();
      if(token!==revision)return;
      refresh(false);
      if(initial&&state.selectedTypeId)control('selected-region').scrollIntoView({block:'start'});
      if(!initial&&map){map.invalidateSize();focusSelectedMap();}
      document.dispatchEvent(new Event('change'));
    }finally{if(token===revision){state.loading=false;restoring=false;}}
  }
  async function mount(){
    await restore(true);mounted=true;
    window.addEventListener('popstate',()=>restore().catch(e=>showWorkspaceError('목록 복원 실패 '+e.message)));
    window.addEventListener('workspaceviewchange',()=>save(true));
  }
  return {activate,save,mount};
})();
