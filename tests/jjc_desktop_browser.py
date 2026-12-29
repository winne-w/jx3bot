"""Desktop layout checks. Run with Playwright Chromium."""
from jjc_mobile_browser import route_request, sync_playwright, fits


def check(browser, file):
    page = browser.new_page()
    page.route("**/*", route_request)
    page.set_default_timeout(3500)
    page.goto("http://localhost/" + file)
    page.wait_for_load_state("networkidle")
    ranking = file == "index.html"
    if ranking:
        page.evaluate("""() => {
            renderListView({items:[{rank:1,server:"长安",name:"VeryLongPlayerName".repeat(4),
                score:3000,kungfu:"花间游"}]},"all","top100");
        }""")
        page.locator(".ranking-list-role-btn").click()
        page.wait_for_selector(".match-row-btn")
        page.locator(".match-row-btn").nth(5).click()
    else:
        page.evaluate("loadMatchDetail(1)")
    pane = "#match-detail-body" if file == "jjc-matchups.html" else "#match-modal .modal-card"
    page.wait_for_selector(".team-player")
    for width in [1280, 701, 800, 861, 960, 1024, 1440, 1920]:
        page.set_viewport_size({"width": width, "height": 768})
        fits(page, "html")
        fits(page, pane)
        if ranking:
            fits(page, "#role-modal .modal-card")
            assert page.locator(".ranking-score").is_visible()
            assert page.locator(".ranking-kungfu-cell").is_visible()
            assert page.evaluate("""()=>Array.from(document.querySelectorAll('.ranking-row.header span')).every(
                (s,i)=>s.offsetLeft===document.querySelectorAll('.ranking-row-list > span')[i].offsetLeft)""")
        close = page.locator("#match-detail-close, #match-modal .modal-close")
        start = close.bounding_box()["y"]
        page.locator(pane).evaluate("e=>e.scrollTop=e.scrollHeight")
        assert abs(close.bounding_box()["y"] - start) < 1
        chip = page.locator(".team-card").last.locator(".talent-chip").nth(5)
        chip.evaluate("e=>e.scrollIntoView({block:'center'})")
        chip.hover()
        fits(page, pane)
        tip = page.locator(".jjc-tooltip")
        tip.wait_for()
        rect = tip.bounding_box()
        assert 0 <= rect["x"] <= width - rect["width"]
        assert 0 <= rect["y"] <= 768 - rect["height"]
        page.mouse.move(1, 1)
        tip.wait_for(state="hidden")
    close.click()
    if ranking:
        page.locator("#role-modal .modal-close").click()
    assert not page.locator(".modal-overlay.show, #match-detail-modal:visible").count()
    print(file, "passed", flush=True)
    page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for file in ("index.html", "jjc-synced-matches.html", "jjc-matchups.html"):
            check(browser, file)
        browser.close()
