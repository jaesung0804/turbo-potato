const EstateReleaseStatus = (() => {
  function koreanDate(value) {
    if (!value) return '미확인';
    if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? '미확인' : new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Seoul'}).format(date);
  }
  function describe(manifest, now=new Date()) {
    const through = koreanDate(manifest.generated_at);
    const collected = koreanDate(manifest.collection?.fetched_at);
    const refresh = manifest.release_status?.transaction_refresh;
    const labels = {
      completed:'최근 실거래 수집 완료', skipped_missing_key:'새 실거래 수집 보류 · 인증 설정 확인 필요',
      not_requested:'이번 배포는 실거래 수집을 요청하지 않았습니다', unknown:'최근 수집 시도 상태 미기록'
    };
    const state = refresh?.status ?? 'unknown';
    const age = Math.floor((Date.parse(koreanDate(now.toISOString()))-Date.parse(through))/86400000);
    return {
      through, collected, built:koreanDate(manifest.release_status?.built_at),
      ageDays:Number.isFinite(age) && age>=0 ? age : null,
      warning:state==='skipped_missing_key', state,
      message:labels[state] ?? labels.unknown,
      text:`거래자료 ${through}까지 · 마지막 수집 ${collected} (한국시간). ${labels[state] ?? labels.unknown}.`,
    };
  }
  function render(manifest, id='release-status') {
    const edition = document.getElementById('model-edition');
    const update = manifest.monthly_results;
    if (edition && update) {
      const price = edition.dataset.result === 'price';
      const active = price ? update.price_applied : update.rank_applied;
      edition.hidden = !active;
      if (active) {
        const previous = manifest.selected_model_edition === 'previous';
        const text = edition.querySelector('span');
        text.textContent = previous ? '이전 공개 결과를 보고 있습니다.' :
          (price ? '가격 모델' : '상승 잠재력 연구 순위') + ' · ' + update.origin +
          ' 기준 · ' + update.published_as_of + ' 사전 산출 · 거래 입력 ' + update.feature_cutoff + '까지' +
          (price ? ' · 가격 산출 ' + manifest.model.nowcast.available_types.toLocaleString('ko-KR') +
                   '/' + manifest.model.nowcast.total_types.toLocaleString('ko-KR') + '개 평형' :
                   ' · 이 순위의 24개월 성과는 미관측');
        if(update.manual_snapshot){
          const v=manifest.model.nowcast,cmp=manifest.model.recent_price_comparison;
          if(price){
            const md=x=>String(x).slice(5).replace('-','.');
            text.textContent='가격 '+md(update.origin)+' · 입력 '+md(update.feature_cutoff)+' · 비교 '+md(cmp.window_start)+'~'+md(cmp.window_end);
            const detail=document.getElementById('price-release-details');
            if(detail)detail.textContent=previous?
              '직전 가격은 12월 1일 월초 기준입니다. 입력 마감은 10월 31일, 비교 거래 마감은 11월 27일, 통계 마감은 10월 6일입니다.':
              '기준가는 '+update.origin+', 입력 마감은 '+update.feature_cutoff+'입니다. 월초 가격 '+v.vintages.published_month_start.toLocaleString('ko-KR')+'개를 유지하고 12월 14일에 '+v.vintages.mid_month_extension.toLocaleString('ko-KR')+'개를 추가로 계산했습니다.';
          }
          else text.textContent=previous?'이전 상승잠재력 · 10월 1일 판단 · 입력 8월 31일까지':
            '12월 1일 판단 · 입력 10월 31일까지 · 11월 30일 산출 · 18~24개월 결과 관측 전';
        }
        const expanded = !price && manifest.potential_release;
        const published = manifest.selected_model_edition === 'published';
        if (expanded) {
          text.textContent = previous ? '이전 서울·광명 · 10월 1일 판단 · 8월 31일 마감' :
            published ? '이전 서울·광명 · 12월 1일 판단 · 11월 30일 사전 산출' :
            '서울 25구·경기 31시군 · 12월 1일 소급 · 12월 14일 수집 · 15일 산출';
        }
        const link = edition.querySelector('a');
        link.textContent = previous || published ? '최신 공개본' : expanded ? '이전 서울·광명 10월' : '직전 공개본';
        function refreshLink() {
          const target = new URL(location.href);
          if (expanded) target.searchParams.delete('asof');
          if (previous || published) target.searchParams.delete('modelEdition');
          else target.searchParams.set('modelEdition', 'previous');
          link.href = target.pathname + target.search + target.hash;
        }
        link.onfocus = link.onpointerenter = link.onclick = refreshLink;
        refreshLink();
      }
    }
    const node=document.getElementById(id);
    if (!node) return;
    const result=describe(manifest);
    node.textContent=(manifest.selected_model_edition==='previous'?'이전 통계 · ':'실거래 통계 · ')+result.text;
    if(update?.manual_snapshot && edition?.dataset.result==='price' && !result.warning){
      const previous=manifest.selected_model_edition==='previous';
      node.textContent=(previous?'직전 통계 ':'거래 통계 ')+result.through+' · 수집 '+result.collected+' (한국)';
    }
    node.classList.toggle('refresh-paused',result.warning);
  }
  return {describe, render, koreanDate};
})();

// Keep the frozen dashboard and the separately dated official trade summary legible at the entry point.
async function renderLatestTradesSummary() {
  const node = document.getElementById('latest-trades-summary');
  if (!node) return;
  try {
    const response = await fetch('data/trades/manifest.json', {cache:'no-cache'});
    if (!response.ok) throw new Error('public snapshot unavailable');
    const m = await response.json();
    const comparison = m.published_year_comparison;
    if (m.schema_version !== 1 || m.detail_kind !== 'complex_exact_area_floor_aggregate' ||
        !m.period || !/^\d{4}-\d{2}-\d{2}$/.test(m.max_contract_date) ||
        !comparison || !Number.isSafeInteger(comparison.new_count)) throw new Error('public summary unavailable');
    node.textContent = ' · 최신 계약일 ' + m.max_contract_date + ' · ' + m.period.start.slice(0,4) +
      '년 신고 ' + comparison.new_count.toLocaleString('ko-KR') + '건(취소 표시 포함) · ' +
      m.provisional_month + ' 계약 잠정';
  } catch {
    node.textContent = ' · 최근 신고 자료의 기준일과 건수를 확인하지 못했습니다.';
  }
}
if (typeof document !== 'undefined' && document.getElementById('latest-trades-summary')) renderLatestTradesSummary();
