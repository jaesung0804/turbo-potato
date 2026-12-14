"""Opt-in end-to-end tests for tabs, browser history, exact links, and local export."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from playwright.sync_api import sync_playwright
from browser_navigation import PROFILES,context,ready


def run(base,output,mode,only=None):
    output.mkdir(exist_ok=True,parents=True)
    errors,traffic,checks=[],Counter(),[]
    def record(case):
        checks.append(case)
        log()
    def log():
        (output/f'{mode}-interactions.json').write_text(json.dumps(dict(base=base,mode=mode,checks=checks,
            traffic=traffic,errors=errors,updated_at=datetime.now(timezone.utc).isoformat()),
            indent=2,ensure_ascii=False),'utf8')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        ctx,page=context(browser,mode,errors,traffic)
        def click(selector):
            link=page.locator(selector).first
            (link.tap if mode=="mobile" else link.click)()
        def goto(path):
            page.goto(base+path,wait_until='domcontentloaded')
        def wait(s):
            page.wait_for_function(s,timeout=45000)
        def visible(selector):
            page.locator(selector).first.wait_for(state="visible",timeout=45000)
        def check_tab(group,name):
            if group=="market":
                visible(f"#panel-{name} li")
                assert page.locator("[data-market-panel]:visible").count()==1
                actual=page.locator('[data-market-tab][aria-selected=true]').get_attribute("data-market-tab")
                encoded=parse_qs(urlsplit(page.url).query).get('tab',['ai'])[0]
            else:
                visible('#walk-'+('panel-' if group=='purpose' else '')+name)
                actual=page.locator('#walk-tab-'+name).get_attribute('aria-selected')
                assert actual=='true'
                actual=name
                encoded=parse_qs(urlsplit(page.url).query).get(group,['complexes' if group=='walk' else 'station'])[0]
            assert name==encoded==actual,(name,encoded,actual,page.url)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),page.url
        def tabs(group,options,prefix):
            for start in options:
                click(prefix+start);check_tab(group,start)
                for dest in options:
                    if dest==start:continue
                    click(prefix+dest);check_tab(group,dest)
                    page.go_back();check_tab(group,start)
                    record(group+' '+start+' -> '+dest+' -> back')
                url=page.url
                page.reload(wait_until='domcontentloaded')
                check_tab(group,start)
                goto(url.removeprefix(base));check_tab(group,start)
                record(group+' direct and reload '+start)
            print(mode,group,'ok',len(checks),flush=True)
        try:
            if only in (None,'tabs'):
                goto('index.html');ready(page,base,'index.html')
                tabs('market',['ai','all','hot','cold'],'#tab-')
                if mode=='mobile':
                    click('[data-workspace-view=map]');visible('#map')
                    assert "view=map" in page.url
                    page.reload(wait_until='domcontentloaded');visible('#map .leaflet-overlay-pane svg')
                    click('[data-workspace-view=list]');visible('#results-pane')
                    page.go_back();visible('#map')
                    page.go_back();visible('#results-pane')
                    record('map and list with reload and history')
                goto('static-location.html');ready(page,base,'static-location.html')
                tabs('walk',['complexes','destinations'],'#walk-tab-')
                tabs('purpose',['station','school','bus_stop'],'#walk-tab-')
            if only in (None,'unit'):
                goto('index.html?tracked=1')
                wait("document.querySelector('#ai-count')?.textContent==='100'")
                visible('#ai-list .ai-row')
                displayed=page.locator("#ai-list .ai-row").first.get_attribute("data-type-id")
                click("#ai-list .ai-row")
                visible('#unit-ask')
                wait("typeof state!=='undefined'&&state.historyReady")
                assert 'unit=' in page.url
                page.reload(wait_until='domcontentloaded')
                visible('#unit-ask')
                assert page.locator("#type-select").input_value()==displayed
                record("tracked list and exact type survive reload")
                click('#unit-ask summary');click('#lookup-floor')
                visible('#ledger-floor')
                page.locator('#ledger-floor').select_option(index=1)
                ref=page.evaluate("""()=>{const draft=state.selectedTypeId; const item=typeItems().find(x=>typeId(x.region,x.building)===draft);
                  return {area:item.building.key.split(' | ').pop().replace('㎡',''),floor:document.querySelector('#ledger-floor').selectedOptions[0].textContent.match(/(-?\\d+)층/)[1]}}""")
                for key,val in [("area",ref["area"]),("floor",ref["floor"]),("date","2026-12-14"),
                                ("ask","80000"),("source","검증용 가상 호가")]:
                    page.locator(f'#unit-ask [name={key}]').fill(val)
                page.locator('#unit-ask [name=confirmed]').check()
                wait("document.querySelector('#ask-result').textContent.includes('할인율')")
                assert '80000' not in page.url and all('80000' not in str(x) for x in traffic)
                record("actual layer loaded and manual quote isolated")
                page.locator('#unit-ask [name=area]').fill("1.23")
                assert "보류" in page.locator("#ask-result").inner_text()
                click('#clear-ask')
                click('.export-menu summary')
                with page.expect_download(timeout=45000) as event:
                    click('#export-comparison')
                workbook=output/(mode+'-tracked.xlsx')
                event.value.save_as(workbook)
                import openpyxl
                wb=openpyxl.load_workbook(workbook,read_only=True)
                sheet=wb['전용별 호가']
                assert sheet.max_row==101 and all(c.value is None for row in sheet.iter_rows(min_row=2,min_col=8,max_col=13) for c in row)
                assert sheet.max_column==33
                for row in sheet.iter_rows(min_row=2):
                    assert all(row[i].data_type=='f' for i in (6,13,14,27,32))
                    assert row[28].value is None and row[29].value is None
                    assert isinstance(row[31].value,(int,float)) and row[31].value>0
                assert wb.sheetnames==['임장 비교','기준 및 출처','전용별 호가']
                wb.close()
                record('real XLSX contains all 100 selected units, empty asks, formulas')
                click('.export-menu summary')
                click('#selected-region a[href*="trades/"]')
                visible('#return-selection')
                wait("document.querySelector('#state')?.textContent.includes('그룹')||document.querySelector('#state')?.textContent.includes('찾지 못')")
                assert page.locator('#error').is_hidden()
                click('#return-selection');visible('#unit-ask')
                assert page.locator("#type-select").input_value()==displayed
                record("unit to trades and safe return")
                goto('index.html?modelEdition=previous')
                wait("document.querySelector('#ai-count')?.textContent==='4,618'")
                assert '10-06' in page.locator('#release-status').inner_text()
                click('#model-edition a')
                wait("document.querySelector('#ai-count')?.textContent==='4,143'")
                record('archived price catalog 4618 -> current 4143')
                print(mode,'unit ok',len(checks),flush=True)
            if only in (None,'cross'):
                goto('potential.html');ready(page,base,'potential.html')
                click('.potential-card-toggle')
                visible('.potential-card-detail')
                selected=page.locator('.potential-card-toggle[aria-expanded=true]').get_attribute('data-potential-key')
                page.reload(wait_until='domcontentloaded');visible('.potential-card-detail')
                assert page.locator('.potential-card-toggle[aria-expanded=true]').get_attribute('data-potential-key')==selected
                click('.potential-card-detail a[href*="evidence/"]')
                visible('#return-selection');visible('#result')
                assert page.locator('#error').is_hidden()
                page.reload(wait_until='domcontentloaded');visible('#result')
                click('#return-selection');visible('.potential-card-detail')
                assert page.locator('.potential-card-toggle[aria-expanded=true]').get_attribute('data-potential-key')==selected
                record('potential -> exact evidence -> reload -> selected candidate')
                click('.potential-card-detail a[href*="index.html"]')
                visible('#unit-ask')
                click('#return-selection');visible('.potential-card-detail')
                record('potential -> current price -> selected candidate')
                goto('potential.html?modelEdition=previous')
                visible('.potential-card')
                assert page.locator('#potential-origin').inner_text().startswith('2026-10')
                assert '3,454' in page.locator('#potential-total').inner_text()
                click('#model-edition a')
                wait("document.querySelector('#potential-origin')?.textContent.includes('2026-12')")
                record('previous and current potential editions')
                goto('trades/');ready(page,base,'trades/')
                for region,district in [('Seoul','11110'),('Gyeonggi','41111'),('Incheon','28275'),('Incheon','28720')]:
                    page.select_option('#region',region);page.select_option('#district',district);click('#search')
                    if district=='28720':
                        wait("document.querySelector('#state')?.textContent.includes('찾지 못')")
                    else:
                        visible('#trade-rows > *')
                    assert page.locator('#error').is_hidden()
                    assert district in page.url
                    record('district detail '+district)
                page.go_back();visible('#trade-rows > *')
                assert page.locator('#district').input_value()=='28275'
                page.reload(wait_until='domcontentloaded');visible('#trade-rows > *')
                record('Incheon trade result restored')
                goto('quantile-validation.html#interval')
                visible('#interval-group')
                keys=page.locator('#interval-group option').evaluate_all("items=>items.map(x=>x.value)")
                for key in keys:
                    page.select_option('#interval-group',key)
                    assert page.locator('#interval-view tbody th').all_text_contents()==[
                        '비교 거래', 'P10 미만', 'P90 초과', '구간 포함률', '평균 폭',
                        'U 중앙값', 'P50 평균절대오차', 'P10 분위수 손실', 'P50 분위수 손실', 'P90 분위수 손실']
                    assert not any(s in page.locator('#interval-view').inner_text() for s in ['undefined','NaN'])
                record(f'{len(keys)} interval groups')
                print(mode,'cross ok',len(checks),flush=True)
            assert not errors,errors
            record('passed')
        except Exception as exc:
            print(mode,page.url[:160],str(exc)[:320],page.locator('body').inner_text()[:200],flush=True)
            page.screenshot(path=output/f'{mode}-error.png')
            errors.append([page.url[:300],str(exc)[:440]])
            raise
        finally:
            log()
            ctx.close()
            browser.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',required=True)
    p.add_argument('--mode',choices=PROFILES,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--only',choices=['tabs','unit','cross'])
    run(**vars(p.parse_args()))
