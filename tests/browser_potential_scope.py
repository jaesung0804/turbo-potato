"""Check the December geography edition through the normal Pages navigation."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from browser_navigation import context, ready


def run(base, output):
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for mode in ("desktop", "mobile"):
            errors, traffic = [], Counter()
            ctx, page = context(browser, mode, errors, traffic)
            click = page.tap if mode == "mobile" else page.click
            url = base+"potential.html"
            page.goto(base, wait_until="domcontentloaded")
            page.wait_for_selector("#ai-list .ai-row")
            assert "인천" in page.locator("#sido-select").text_content()
            click('nav a[data-page="potential.html"]')
            ready(page, base, "potential.html")
            expect(page.locator("#potential-total")).to_have_text("10,250")
            summary = page.locator("#geography")
            for phrase in ("서울 25구·경기 31시군", "31일", "61일", "180일 거래량", "67.45%", "84.25%",
                           "61.85%", "56.86%", "성능 우위는 미확정"):
                expect(summary).to_contain_text(phrase)
            assert page.locator("#potential-district option[value^='28']").count() == 0
            assert page.locator("#potential-district option").count() == 72
            page.screenshot(path=output/f"{mode}-scope.png")
            if not page.locator(".potential-filter-disclosure").evaluate("e=>e.open"):
                click(".potential-filter-disclosure > summary")
            selected = {}
            for region, count, gu, label in (("11", 25, "11110", "종로구"), ("41", 47, "41461", "용인시 처인구")):
                page.select_option("#potential-region", region)
                expect(page.locator("#potential-district option")).to_have_count(count)
                widget = "[data-filter='potential-district']"
                click(widget+" summary")
                page.fill(widget+" input[type=search]", label)
                click(widget+f" input[value='{gu}']")
                click(widget+" .multi-filter-close")
                page.wait_for_function("gu=>new URLSearchParams(location.search).get('district')===gu", arg=gu)
                expect(page.locator(".potential-location").first).to_contain_text(label)
                click(".potential-card-toggle")
                detail = page.locator(".potential-card-detail")
                expect(detail).to_contain_text("관측 전")
                selected[label] = page.locator("[data-potential-key][aria-expanded=true]").get_attribute("data-potential-key")
                with page.expect_download() as dl:
                    click("#potential-export")
                path = output/f"{mode}-{gu}.csv"
                dl.value.save_as(path)
                with path.open(encoding="utf-8-sig", newline="") as fh:
                    rows = list(csv.DictReader(fh))
                assert rows[0]["식별키"] == selected[label]
                assert all(r["지역"] == label and not r["실현 초과변화(%)"] and "관측 전" in r["관측 상태"] for r in rows)
                expect(page.locator("#potential-result-count")).to_contain_text(f"{len(rows):,}개 평형")
                if gu == "41461":
                    assert len(rows) == 136
                    assert parse_qs(urlsplit(page.url).query)["selected"] == [selected[label]]
                    page.reload(wait_until="domcontentloaded")
                    expect(detail).to_be_visible()
                    assert page.locator(".potential-rank b").evaluate_all(
                        "els=>els.every(el=>el.scrollWidth<=el.clientWidth+1)")
                print(mode, label, len(rows), "filtered and exported", flush=True)
            for code, name in (("41800", "연천군"), ("41820", "가평군")):
                page.goto(url+"?district="+code)
                click(".potential-card-toggle")
                note = page.locator(".observation-note")
                expect(note).to_contain_text(name)
                expect(note).to_contain_text("적중률 —")
                assert "0%" not in note.text_content()
                note.scroll_into_view_if_needed()
                page.screenshot(path=output/f"{mode}-{code}.png")
            for path, total in (("?asof=published","2,815"), ("?modelEdition=previous","3,454")):
                page.goto(url+path)
                expect(page.locator("#potential-total")).to_have_text(total)
                expect(page.locator("#model-edition")).to_contain_text("이전 서울·광명")
                click("#model-edition a")
                expect(page.locator("#potential-total")).to_have_text("10,250")
            page.goto(url+"?lag=stable")
            expect(page.locator("#potential-result-count")).to_contain_text("588개 평형")
            click('nav a[data-page="potential-validation.html"]')
            ready(page, base, "potential-validation.html")
            expect(page.locator("#lag-study")).to_contain_text("이전 서울·광명")
            assert not errors, errors
            (output/f"{mode}-scope.json").write_text(json.dumps(
                dict(base=base, selected=selected, errors=errors, traffic=traffic, version=browser.version),
                ensure_ascii=False, indent=2), "utf-8")
            ctx.close()
            print(mode, "geography, sparse areas and archives passed", flush=True)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--output", type=Path, required=True)
    run(**vars(parser.parse_args()))
