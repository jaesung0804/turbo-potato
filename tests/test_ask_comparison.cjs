const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const files=['web/estate-export.js','web/ask-comparison.js','web/xlsx-export.js'];
const world={TextEncoder,Uint8Array,DataView,Date,Intl};
vm.runInNewContext(files.map(p=>fs.readFileSync(p,'utf8')).join('\n')+
  '\nthis.ask=EstateAsks;this.ex=EstateExport;this.x=EstateXlsx;',world);
const {ask,ex,x}=world;
const item={region:{code:'11110:예시동',dong_name:'예시동',gu_name:'종로구',sido_name:'서울특별시'},
  building:{building_name:'검증용',key:'종로구 예시동 1 검증용 | 84.9876㎡',complex_key:'종로구 예시동 1 검증용',area_type:'전용 84.9876㎡ (25.7평)',built_year:2010}};
const rec={current_valuation:{floor:7,price_billion:8,status:'available',quantiles:{status:'available',prices_billion:{p10:7,p50:8,p90:9}}}};
const ref=ask.reference(item,rec),limit='2026-12-14';
const input={confirmed:true,area:84.9876,floor:9,ask:76000,date:'2026-12-14',source:'확인 테스트'};
assert.equal(ref.p50,80000);assert.equal(ask.discount(ref,input,limit),0.05);
for(const patch of [{confirmed:false},{area:84.99},{floor:10},{floor:8.5},{floor:0},{ask:null},{ask:-1},{ask:1.2},
    {date:'2026-02-29'},{date:'2026-12-15'},{date:''},{source:'  '}]){
  assert.equal(ask.discount(ref,{...input,...patch},limit),null,JSON.stringify(patch));
}
assert.equal(ask.discount({...ref,floor:null},input,limit),null);
assert.equal(ask.discount({...ref,floor:-1},{...input,floor:1},limit),null);
assert.equal(ask.discount(ref,{...input,ask:80000},limit),0);
assert.equal(ask.discount(ref,{...input,ask:84000},limit),-.05);
const p=ex.empty();p.destinations[0].name='가상 목적지';
const k=ex.key(item),route={destination:p.destinations[0].name,mode:'transit',day:'weekday',departure_time:'08:00',
    source_url:'https://map.naver.com/p/directions/test',observed_at:'2026-03-01',minutes:35};
p.routes[k]={groom_work:route};
assert.equal(ask.verifiedProfile(p,[item],ex).routes[k].groom_work.minutes,35);
for(const patch of [{departure_time:'07:00'},{mode:'car'},{destination:'다른 곳'},{observed_at:'2026-02-30'},{minutes:0},
 {day:'weekend'},{source_url:'https://map.naver.com/unverified'},{origin_key:'different'}]){
  p.routes[k].groom_work={...route,...patch};assert.equal(ask.verifiedProfile(p,[item],ex).routes[k].groom_work,undefined);
}
const sets=ex.sheets([item],{year:'2026',recommendationFor:()=>rec,dataThrough:limit});
ask.augment(sets,[item],()=>rec,{collection:{cutoff:limit},model:{recent_price_comparison:{window_start:'2026-09-13',window_end:'2026-12-11'}},monthly_results:{origin:'2026-12-01'}});
assert.equal(sets[2].name,'전용별 호가');assert.equal(sets[2].rows[0][6].result,.25);
assert.ok(sets[2].rows[0].slice(7,13).every(c=>c==null||c===''));
assert.equal(sets[2].rows[0][14].result,null);assert.equal(sets[2].rows[0].length,sets[2].columns.length);
assert.equal(sets[2].rows[0][13].formula.includes('ABS(J2-C2)>2'),true);
assert.equal(sets[2].rows[0][31],84.9876);
assert.equal(sets[2].rows[0][30],1);
assert.ok(sets[2].rows[0][32].formula.includes('MATCH(AC2&"평대 호가"'));
assert.ok(sets[2].rows[0][27].formula.includes('AG2<>K2'));
assert.ok(sets[2].rows[0][13].formula.includes('AB2="동일 매물 확인"'));
if(process.argv[2])fs.writeFileSync(process.argv[2],x.build(sets));
console.log('Exact-area / confirmed asks, boundary cases and private route filters passed.');
