/* Link public snapshots using their original property and area identity. */
const CandidateLinks = (() => {
  const regions = {'11':'Seoul','41':'Gyeonggi','28':'Incheon'};
  const clean = s => String(s ?? '').normalize('NFKC').trim().replace(/\s+/g, ' ');
  function parcel(value) {
    const parts = /^(산)?(\d+)(?:-(\d+))?$/.exec(clean(value));
    if (!parts || !Number(parts[2])) return '';
    return (parts[1] || '') + parts[2].replace(/^0+/, '') + (Number(parts[3]) ? '-' + parts[3].replace(/^0+/, '') : '');
  }
  function area(value) {
    const s = clean(value);
    if (!/^\d+(?:\.\d+)?$/.test(s) || Number(s) <= 0 || !Number.isFinite(Number(s))) return '';
    const [whole, frac = ''] = s.split('.');
    const digits = frac.replace(/0+$/, '');
    return (whole.replace(/^0+/, '') || '0') + (digits ? '.' + digits : '');
  }
  function normalize(v) {
    const district = /^\d{5}$/.test(v.district) ? String(v.district) : '';
    const region = v.region || regions[district.slice(0,2)] || '';
    return {region, district, district_name:clean(v.district_name), dong:clean(v.dong),
      complex:clean(v.complex), parcel:parcel(v.parcel), area:area(v.area)};
  }
  function exact(v) {
    return Object.values(regions).includes(v.region) && (v.district || v.district_name) &&
      (!v.district || regions[v.district.slice(0,2)] === v.region) && v.dong && v.complex && v.parcel && v.area;
  }
  function fromCandidate(row) {
    return normalize({district:row.gu, district_name:row.district, dong:row.dong, complex:row.name, parcel:row.lot, area:row.area});
  }
  function fromHome(region, building) {
    const prefix = region.gu_name+' '+region.dong_name+' ';
    const suffix = ' '+building.building_name;
    const key = String(building.key || ''), complex = String(building.complex_key || '');
    const areaPart = key.startsWith(complex+' | ') ? /^(\d+(?:\.\d+)?)㎡$/.exec(key.slice(complex.length+3)) : null;
    const lot = complex.startsWith(prefix) && complex.endsWith(suffix) ? complex.slice(prefix.length, -suffix.length) : '';
    return normalize({district:region.gu_code, district_name:region.gu_name, dong:region.dong_name,
      complex:building.building_name, parcel:lot, area:areaPart?.[1]});
  }
  async function areaKey(v) {
    if (!v.district || !exact(v)) return '';
    async function digest(fields) {
      const bytes = new TextEncoder().encode(JSON.stringify(fields));
      const buffer = await crypto.subtle.digest('SHA-256',bytes);
      return Array.from(new Uint8Array(buffer),x=>x.toString(16).padStart(2,'0')).join('');
    }
    const cid = await digest(['source_complex_v1',v.district,v.dong,v.parcel,v.complex]);
    return digest(['source_exact_area_v1',cid,v.area]);
  }
  function siteRoot() {
    return new URL(/\/(trades|evidence)\/(?:index\.html)?$/.test(location.pathname) ? '../' : './', location.href);
  }
  function safeReturn(value) {
    if (!value || value.length > 8192) return null;
    try {
      const base=siteRoot(), u=new URL(value,base);
      if(u.origin!==base.origin || u.username || u.password || !['','index.html','potential.html','evidence/','trades/'].some(p=>u.pathname===base.pathname+p)) return null;
      return u;
    } catch {return null;}
  }
  function href(page, unit, {floor=null, back=location.pathname+location.search+location.hash}={}) {
    const url=new URL(page+'/',siteRoot()), p=new URLSearchParams();
    for(const [k,v] of Object.entries(unit)) if(v) p.set(k,v);
    if(!exact(unit)) p.set('scopeOnly','1');
    if(floor!==null && floor!=='' && /^-?\d{1,8}$/.test(String(floor))) p.set('floor',String(floor));
    let dest=safeReturn(back);
    if(dest) {
      // Preserve the original candidate across evidence and trade screens.
      const prior=safeReturn(dest.searchParams.get('return') || new URLSearchParams(dest.hash.slice(1)).get('return'));
      if(prior && (prior.pathname.endsWith('/potential.html') || prior.pathname.endsWith('/index.html') || prior.pathname===siteRoot().pathname)) dest=prior;
      const q=dest.searchParams, hash=new URLSearchParams(dest.hash.slice(1));
      q.delete('return'); if(hash.has('return')) {hash.delete('return');dest.hash=hash.toString();}
      p.set('return',dest.pathname+dest.search+dest.hash);
    }
    if(page==='evidence') url.hash=p.toString(); else url.search=p.toString();
    return url.href;
  }
  function setReturn(link, value) {
    const dest=safeReturn(value);
    link.hidden=!dest;
    if(dest) {
      link.href=dest.href;
      link.textContent=dest.pathname.endsWith('potential.html')?'선택한 후보로 돌아가기':dest.pathname.endsWith('/evidence/')?'선택한 근거로 돌아가기':dest.pathname.endsWith('/trades/')?'실거래 조회로 돌아가기':'단지 탐색으로 돌아가기';
    } else link.removeAttribute('href');
  }
  return {normalize,exact,fromCandidate,fromHome,areaKey,area,parcel,href,safeReturn,setReturn,clean};
})();
