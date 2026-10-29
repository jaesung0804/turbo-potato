export function selectionError(s) {
  if (!s.key) return {field:'area',message:'단지와 정확한 면적을 선택하세요.'};
  if (s.floor !== null && (!Number.isSafeInteger(s.floor))) return {field:'floor',message:'층은 정수로 입력하세요.'};
  if (s.floor !== null && Math.abs(s.floor)>99999999) return {field:'floor',message:'층은 부호를 제외하고 8자리 이내 정수로 입력하세요.'};
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s.reference_date || '')) return {field:'date',message:'기준일은 YYYY-MM-DD로 입력하세요.'};
  if (s.reference_date.startsWith('0000-')) return {field:'date',message:'연도는 0001년부터 입력하세요.'};
  const d = new Date(s.reference_date + 'T00:00:00Z');
  if (!Number.isFinite(d.valueOf()) || d.toISOString().slice(0,10) !== s.reference_date) return {field:'date',message:'존재하는 날짜를 입력하세요.'};
  if(s.reference_date!=='2026-10-06') return {field:'date',message:'정적 요약은 2026-10-06 기준만 제공합니다. 다른 날짜는 로컬 원자료 API에서 조회하세요.'};
  return null;
}

export function validateSelection(s) { return selectionError(s)?.message ?? null; }

export function createFlow(fetchContext, onState) {
  let revision = 0, active = null;
  let state = {selection:{key:null,floor:null,reference_date:'2026-08-31'},loading:false,result:null,error:null,errorField:null};
  const emit = () => onState(structuredClone(state));
  const invalidate = selection => {
    revision++; active?.abort(); active=null;
    state={selection:{...selection},loading:false,result:null,error:null,errorField:null}; emit();
  };
  const request = async () => {
    const selection={...state.selection}, token=++revision;
    active?.abort(); active=new AbortController(); const signal=active.signal;
    const invalid=selectionError(selection);
    state={selection,loading:false,result:null,error:invalid?.message??null,errorField:invalid?.field??null};
    if(state.error){emit();return;}
    state.loading=true;emit();
    try{
      const result=await fetchContext(selection,signal);
      if(token!==revision) return;
      const echo=result.request_echo;
      if(result.candidate?.key!==selection.key || echo?.key!==selection.key || echo?.floor!==selection.floor || echo?.reference_date!==selection.reference_date || echo?.scenario!==selection.scenario)
        throw new Error('선택과 응답이 일치하지 않아 결과를 표시하지 않았습니다.');
      state={selection,loading:false,result,error:null,errorField:null}; emit();
    }catch(error){
      if(token!==revision) return;
      state={selection,loading:false,result:null,error:error.name==='AbortError'?'조회가 취소되었습니다.':String(error.message||'조회 실패'),errorField:null}; emit();
    }
  };
  return {invalidate,request,getState:()=>structuredClone(state)};
}
