"""Manual verification of intermediate widths and same-site links on a staged or public bundle."""
import argparse
from collections import Counter
import json
from pathlib import Path
from urllib.parse import urlsplit, unquote
from playwright.sync_api import sync_playwright
from browser_navigation import ROUTES, context, ready


def run(base, output):
    errors, traffic, links, anchors, sizes = [], Counter(), set(), {}, {}
    output.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        ctx, page = context(browser, "mobile", errors, traffic)
        try:
            for name in ROUTES:
                page.goto(base+name, wait_until="domcontentloaded")
                ready(page, base, name)
                for width in (320, 360, 430, 768, 820, 1024, 1280):
                    page.set_viewport_size(dict(width=width, height=900))
                    page.evaluate("()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok)))")
                    results = page.evaluate("""()=>{
                      const a=[...document.querySelectorAll('nav[data-site-page] a[data-page]')];
                      return {body:document.documentElement.scrollWidth,viewport:innerWidth,
                        offscreen:a.filter(x=>{const r=x.getBoundingClientRect();
                            return r.left<0||r.right>innerWidth+1||r.height<32||x.scrollWidth>x.clientWidth+1
                        }).map(x=>x.textContent),broken:/undefined|NaN|\\[object Object\\]/.test(document.body.innerText)};
                    }""")
                    sizes.setdefault(name, {})[width] = results
                    if (results["body"]>width+1 or results["viewport"]!=width or results["offscreen"] or results["broken"]):
                        errors.append([name,width,results])
                        page.screenshot(path=output/(name.replace("/","-")+"-"+str(width)+".png"))
                anchors[name] = set(page.locator("[id]").evaluate_all("ns=>ns.map(n=>n.id)"))
                for href in page.locator("a[href]").evaluate_all("ns=>ns.map(n=>n.href)"):
                    if href.startswith(base):
                        parts = urlsplit(href[len(base):])
                        route = parts.path or "index.html"
                        if route.endswith("index.html") and "/" in route:
                            route = route[:-10]
                        if route in ROUTES or route.endswith((".html","/")):
                            links.add((name, route, unquote(parts.fragment)))
                    elif href.startswith("http") and urlsplit(href).netloc==urlsplit(base).netloc:
                        errors.append([name,"left the Pages base",urlsplit(href).path])
                print(name,len(sizes[name]),"widths checked",len(errors),"issues",flush=True)
                page.set_viewport_size(dict(width=390,height=844))
            for name,route,fragment in sorted(links):
                if route not in anchors or (fragment and fragment not in anchors[route]):
                    errors.append([name,"broken destination",route,fragment])
        finally:
            (output/"breakpoints.json").write_text(json.dumps(dict(sizes=sizes,errors=errors,
                links=sorted(links),data_responses=traffic),ensure_ascii=False,indent=2),encoding="utf8")
            ctx.close()
            browser.close()
    print(len(links), "unique page destinations per source",len(errors),"issues",errors[:5])
    assert not errors


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",required=True)
    p.add_argument("--output",type=Path,required=True)
    run(**vars(p.parse_args()))
