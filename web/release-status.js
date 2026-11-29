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
    const node=document.getElementById(id);
    if (!node) return;
    const result=describe(manifest);
    node.textContent='모델 비교 화면 · '+result.text;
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
