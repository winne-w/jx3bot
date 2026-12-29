"""Run directly with Playwright Chromium, no live APIs required."""
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from playwright.sync_api import sync_playwright

PUBLIC = Path(__file__).resolve().parents[1] / "public"
ICON = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="


def team(won):
    return dict(won=won, players_info=[
        dict(role_name=name, server="长安", kungfu="花间游", person_name=name,
             armors=[dict(icon=ICON, name="剑", quality=5, score=123)] * 12 + [dict(name="无图", pos="腰带")],
             talents=[dict(icon=ICON, name="奇穴", desc="说明" * 80)] * 12)
        for name in (["甲", "乙", "丙"] if won else ["丁", "戊", "己" * 16])
    ])


def route_request(route):
    url = urlparse(route.request.url)
    path = PUBLIC / Path(url.path).name
    if url.hostname != "localhost":
        return route.abort()
    if path.is_file():
        return route.fulfill(path=path)
    query = parse_qs(url.query)
    data = {}
    if url.path.endswith("role-recent"):
        data = dict(player=dict(server="长安", name=query["name"][0]),
                    recent_matches=[dict(match_id=i, won=True, kungfu="花间游")
                                    for i in range(1, 24)])
    elif url.path.endswith("match-detail"):
        data = dict(detail=dict(basic_info={}, team1=team(True), team2=team(False)))
    route.fulfill(json=dict(status_code=0, data=data))


def fits(page, selector):
    diff = page.locator(selector).first.evaluate("e=>e.scrollWidth-e.clientWidth")
    assert diff <= 1, (selector, diff)


def run(browser, width, file):
    page = browser.new_page(viewport={"width": width, "height": 680}, has_touch=width < 700)
    page.set_default_timeout(2500)
    page.route("**/*", route_request)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("http://localhost/" + file)
    page.wait_for_load_state("networkidle")
    ranking = file == "index.html"
    desktop = width > 700
    if ranking:
        page.evaluate("""() => {
            renderMetadataList([{timestamp:1800000000,week:1,season:"春"}],["春"],"春");
            renderListView({items:Array.from({length:30}, (_,i)=>({
                rank:i+1, server:"长安", name:i?"甲":"长名字".repeat(10), score:3333, kungfu:"花间游"
            }))},"all","top100");
            grid.insertAdjacentHTML('afterbegin',renderList("top100","dps",[["花间游",10]],50,{}));
        }""")
        if not desktop:
            assert page.locator(".bar").first.bounding_box()["width"] > width / 2
            assert page.locator(".ranking-kungfu-cell").first.is_visible()
        fits(page, "html")
        delayed = []
        if not desktop:
            page.route("**/role-recent?*", lambda r: delayed.append(r), times=1)
        page.locator(".ranking-list-role-btn").nth(15).click()
        if not desktop:
            page.wait_for_selector(".mobile-role .modal-loading")
            page.go_back()
            page.wait_for_function("history.state.depth === 0")
            route_request(delayed.pop())
            page.wait_for_selector(".match-row-btn", state="attached")
            page.go_forward()
        page.wait_for_selector(".match-row-btn")
        root_y = page.evaluate("scrollY")
        page.locator(".match-row-btn").nth(12).click()
        if not desktop:
            role_y = page.locator("#role-modal-body").evaluate("e=>e.scrollTop")
    else:
        if not desktop:
            page.route("**/match-detail?*", lambda r: r.fulfill(status=503, body=""), times=1)
        page.evaluate("loadMatchDetail(1)")
        if not desktop:
            page.get_by_text("对局加载失败，点击重试").tap()
    if desktop:
        page.wait_for_selector("#match-modal .team-player, #match-detail-body .team-player")
        assert not page.locator(".jjc-panel").count()
        page.keyboard.press("Escape")
        if ranking:
            assert page.locator("#role-modal").is_visible()
            page.keyboard.press("Escape")
        assert not page.locator("#match-modal.show, #match-detail-modal:visible").count()
    else:
        page.wait_for_selector(".mobile-build")
        fits(page, "html")
        fits(page, ".mobile-body")
        assert page.locator(".mobile-build").count() == 6
        if ranking:
            fits(page, "#role-modal-body")
            assert page.locator(".mobile-build[open]").count() == 1
        page.locator(".mobile-build summary").last.tap()
        page.locator(".mobile-build").last.locator(".icon-chip").first.tap()
        page.wait_for_selector(".jjc-sheet")
        assert "123" in page.locator(".jjc-sheet").inner_text()
        page.go_back()
        page.wait_for_selector(".jjc-sheet", state="detached")
        page.locator(".mobile-build").last.locator(".talent-chip").first.tap()
        assert "说明" in page.locator(".jjc-sheet").inner_text()
        page.locator(".jjc-sheet button").tap()
        page.wait_for_selector(".jjc-sheet", state="detached")
        fits(page, ".mobile-body")
        page.locator(".mobile-name").last.evaluate("e=>e.scrollIntoView({block:'center'})")
        scroll = page.locator(".mobile-body").evaluate("e=>e.scrollTop")
        assert scroll > 0 and page.locator(".mobile-header").first.bounding_box()["y"] == 0
        page.locator(".mobile-name").last.tap()
        page.locator(".mobile-record").nth(1).tap()
        page.wait_for_selector("dialog:nth-last-of-type(1) .mobile-build")
        page.locator(".mobile-header").last.locator("button").first.tap()
        page.wait_for_function("history.state.depth === " + str(3 if ranking else 2))
        page.go_back()
        page.wait_for_selector(".mobile-record", state="detached")
        assert abs(page.locator(".mobile-body").evaluate("e=>e.scrollTop") - scroll) < 2
        page.go_forward()
        page.wait_for_selector(".mobile-record")
        page.locator(".mobile-header").last.locator("button").last.tap()
        page.wait_for_function("history.state.depth === 0")
        if ranking:
            assert abs(page.evaluate("scrollY") - root_y) < 2
            page.go_forward()
            page.wait_for_selector(".mobile-role")
            assert page.locator("#role-modal-body").evaluate("e=>e.scrollTop") == role_y
            page.locator(".mobile-role .modal-close").tap()
            page.wait_for_function("history.state.depth === 0")
    assert not errors, errors
    page.close()
    print(width, file, "OK", flush=True)


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width in (320, 360, 390, 430, 1440):
            for file in ("index.html", "jjc-synced-matches.html", "jjc-matchups.html"):
                run(browser, width, file)
        browser.close()
