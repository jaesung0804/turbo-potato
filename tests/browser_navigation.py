"""Explicit browser QA on a saved or published Pages artifact. No API calls or mocks.

Requires Playwright and Chrome on a QA workstation. Run under a /turbo-potato/
prefix so nested directory links and the deployed site share the same routing.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROUTES = ["index.html","trades/","potential.html","evidence/","research.html","quantile-validation.html",
          "potential-validation.html","static-location.html","model.html"]
READY = """name=>{
  const el=s=>document.querySelector(s), text=s=>el(s)?.textContent??'';
  if(el('nav[data-site-page]')?.dataset.sitePage!==name)return false;
  const audit=el('[data-audit]');
  if(audit&&!audit.hidden&&audit.dataset.ready!=='true')return false;
  switch(name){
    case 'index.html':return !!el('#ai-list .ai-row')&&!!el('#map .leaflet-overlay-pane svg')&&text('#ai-count')==='4,143'&&text('#release-status').includes('2026-12-11');
    case 'trades/':return text('#comparison').includes('249,683')&&text('#period').includes('2026-12-14')&&!!el('#region option[value]');
    case 'potential.html':return !!el('.potential-card')&&text('#potential-origin').includes('2026-12-01');
    case 'evidence/':return text('#global-summary').includes('57,444')&&!!el('#region option[value]');
    case 'research.html':return !!el('#tracking')&&text('#snapshot-date').includes('2026-12-11')&&text('#tracking').includes('2027-04-14');
    case 'quantile-validation.html':return text('#interval-view').includes('29,053');
    case 'potential-validation.html':return text('#lag-study').includes('0.183');
    case 'static-location.html':return !el('#walk-body')?.hidden&&text('#walk-load-status').includes('42개');
    case 'model.html':return text('#model-status').includes('estate-quantile')&&text('[data-audit]').includes('36,451');
  }
}"""
PROFILES = {"mobile":(390,844), "desktop":(1440,900)}


def context(browser, mode, errors, traffic):
    width,height = PROFILES[mode]
    ctx=browser.new_context(viewport={"width":width,"height":height},is_mobile=mode=="mobile",
                        has_touch=mode=="mobile",locale="ko-KR",timezone_id="Asia/Seoul",accept_downloads=True)
    page=ctx.new_page()
    page.set_default_timeout(45000)
    page.on("pageerror",lambda e:errors.append(["script",str(e)[:250]]))
    def response(r):
        path=urlsplit(r.url).path
        if r.status>=400:
            errors.append(["http",r.status,path])
        if "/data/" in path or path.endswith((".json",".json.gz")):
            traffic[path] += 1
    def failed(request):
        reason=request.failure or "unknown failure"
        if reason!="net::ERR_ABORTED" and request.resource_type in ("document","script","stylesheet","fetch","xhr"):
            errors.append(["network",reason,urlsplit(request.url).path])
    page.on("response",response)
    page.on("requestfailed",failed)
    return ctx,page


def ready(page,base,name):
    page.wait_for_function(READY,arg=name)
    expected=base+name
    assert page.url==expected,(page.url,expected)
    nav=page.locator('nav[data-site-page] a[data-page]')
    assert nav.evaluate_all("a=>a.map(t=>t.dataset.page)")==ROUTES
    assert page.locator('nav[data-site-page] [aria-current=page]').count()==1
    assert page.locator('nav[data-site-page] [aria-current=page]').get_attribute('data-page')==name
    assert nav.evaluate_all("a=>a.every(t=>t.getBoundingClientRect().height>=32&&t.getBoundingClientRect().right<=innerWidth+1)")
    layout=page.evaluate("[document.documentElement.scrollWidth,innerWidth]")
    assert layout[0]<=layout[1]+1,(name,layout)


def run(base,output,mode,direct_only=False):
    errors,traffic,results = [],Counter(),dict(profile=mode,base=base,direct=[],reload=[],pairs=[],back=[])
    output.mkdir(exist_ok=True,parents=True)
    progress=output/(mode+".json")
    def log():
        progress.write_text(json.dumps(dict(results,errors=errors,data_responses=traffic,
            updated_at=datetime.now(timezone.utc).isoformat()),ensure_ascii=False,indent=2),"utf-8")
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        ctx,page=context(browser,mode,errors,traffic)
        try:
            page.goto(base,wait_until="domcontentloaded")
            page.wait_for_function(READY,arg="index.html")
            assert page.url==base
            page.reload(wait_until="domcontentloaded")
            page.wait_for_function(READY,arg="index.html")
            results["root_and_reload"]=True
            for i,name in enumerate(ROUTES):
                page.goto(base+name,wait_until="domcontentloaded")
                ready(page,base,name)
                results["direct"].append(name)
                page.reload(wait_until="domcontentloaded")
                ready(page,base,name)
                results["reload"].append(name)
                page.screenshot(path=output/f"{mode}-{i}.png")
                log()
                if not direct_only:
                    for next_name in ROUTES:
                        if name==next_name: continue
                        link=page.locator(f'nav[data-site-page] a[data-page="{next_name}"]')
                        (link.tap if mode=="mobile" else link.click)()
                        ready(page,base,next_name)
                        results["pairs"].append([name,next_name])
                        page.go_back(wait_until="domcontentloaded")
                        ready(page,base,name)
                        results["back"].append([next_name,name])
                        log()
                print(mode,name,"direct/reload ok, pairs",len(results["pairs"]),"back",len(results["back"]),"errors",len(errors),flush=True)
            assert not errors,errors[:5]
            assert len(results["pairs"])==len(results["back"])==(0 if direct_only else 72)
            results["passed"]=True
        except Exception as exc:
            print("Failed",page.url,str(exc)[:260],page.locator("body").inner_text()[:220],flush=True)
            page.screenshot(path=output/(mode+"-error.png"))
            errors.append(["assertion",page.url,str(exc)[:350]])
            raise
        finally:
            log()
            ctx.close()
            browser.close()


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base",required=True)
    cli.add_argument("--output",required=True,type=Path)
    cli.add_argument("--mode",choices=PROFILES,required=True)
    cli.add_argument("--direct-only",action="store_true")
    run(**vars(cli.parse_args()))
