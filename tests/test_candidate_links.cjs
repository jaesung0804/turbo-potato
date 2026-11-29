// Keep identity and return links consistent across the public Pages prefix.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {webcrypto} = require('node:crypto');
const base = 'https://example.test/turbo-potato/';
const ctx = {URL, URLSearchParams, crypto:webcrypto, TextEncoder, location:new URL(base+'potential.html')};
const links = vm.runInNewContext(fs.readFileSync('web/candidate-links.js','utf8')+'\nCandidateLinks',ctx);
const unit = links.fromCandidate({gu:'41210',district:'광명시',dong:'철산동',lot:'00449-000',name:'주공12',area:'53.4600'});
assert.equal(unit.parcel,'449');
assert.equal(unit.area,'53.46');
assert.equal(links.exact(links.normalize({...unit,region:'Seoul'})),false);
assert.ok(!links.exact(links.normalize({...unit,parcel:'블록'})));
const complex='광명시 철산동 449 주공12';
const home=links.fromHome({gu_code:'41210',gu_name:'광명시',dong_name:'철산동'},
  {complex_key:complex,key:complex+' | 53.4600㎡',building_name:'주공12'});
assert.deepEqual({...home},{...unit});
assert.ok(!links.exact(links.fromHome({gu_code:'41210',gu_name:'광명시',dong_name:'소하동'},
  {complex_key:complex,key:complex+' | 53.46㎡',building_name:'주공12'})));
const url=new URL(links.href('trades',unit,{floor:-1}));
assert.equal(url.pathname,'/turbo-potato/trades/');
assert.equal(url.searchParams.get('floor'),'-1');
assert.ok(!url.searchParams.has('scopeOnly'));
assert.equal(links.safeReturn('https://example.net/'),null);
assert.equal(links.safeReturn('/another-site/potential.html'),null);
assert.equal(links.safeReturn('javascript:void(0)'),null);
ctx.location=url;
assert.equal(new URLSearchParams(new URL(links.href('evidence',unit,{floor:0})).hash.slice(1)).get('return'),'/turbo-potato/potential.html');
(async()=>{
  assert.equal(await links.areaKey(unit),'157f2850cc82977287e922be680a8affa8b5554fbe22cf3f2c5b98a86f2a7858');
  for(const field of ['district','dong','complex','parcel','area']){
    const changed=field==='district'?'41220':field==='parcel'?'450':field==='area'?'53.461':'다른 값';
    assert.notEqual(await links.areaKey({...unit,[field]:changed}),await links.areaKey(unit));
  }
  console.log('Candidate and home identity, public return paths, five exact-key fields passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
