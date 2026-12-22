"""Run against a local or public Vigil simulator using Playwright and Chrome."""
import sys

from playwright.sync_api import expect, sync_playwright


def check(url):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        desktop = browser.new_page(viewport={"width": 1370, "height": 960})
        mobile = browser.new_page(viewport={"width": 390, "height": 850})
        for p in [desktop, mobile]:
            p.goto(url)
            expect(p.locator("#send")).to_be_enabled()
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        desktop.click("#send")
        expect(desktop.locator("#score")).to_have_text("8/10")
        expect(desktop.locator("#badge")).to_have_text("Outgoing locked")
        expect(desktop.locator("#note")).not_to_contain_text("Requesting",timeout=21000)
        print(desktop.inner_text("#note"))
        desktop.reload()
        expect(desktop.locator("#amount")).to_have_value("25")
        desktop.click("#send")
        expect(desktop.locator("#decision")).to_contain_text("Blocked")
        expect(desktop.locator("#total")).to_have_text("1 posted · $1,500")
        desktop.locator("#list button").last.click()
        expect(desktop.locator("#score")).to_have_text("8/10")
        mobile.click("#usual")
        mobile.fill("#amount","1000")
        mobile.click("#send")
        expect(mobile.locator("#total")).to_have_text("1 posted · $1,000")
        expect(mobile.locator("#score")).to_be_empty()
        mobile.fill("#amount","1500")
        mobile.click("#send")
        expect(mobile.locator("#score")).to_have_text("3/10")
        expect(mobile.locator("#badge")).to_have_text("Active")
        assert mobile.inner_text("#account") != desktop.inner_text("#account")
        mobile.click("#reset")
        mobile.click("#risk")
        mobile.click("#send")
        expect(mobile.locator("#badge")).to_have_text("Outgoing locked")
        mobile.click("#send")
        expect(mobile.locator("#decision")).to_contain_text("Blocked")
        assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth")
        print("PASS: isolated sessions, threshold, review, lock, reload, history, rejection, reset")
        desktop.click("#confirm")
        expect(desktop.locator("#badge")).to_have_text("Active")
        desktop.click("#send")
        expect(desktop.locator("#total")).to_have_text("2 posted · $1,525")
        desktop.reload()
        expect(desktop.locator("#resolution")).to_contain_text("lock released")
        with desktop.expect_download() as download:
            desktop.click("#export")
        import json
        report = json.loads(download.value.path().read_text())
        assert report["cases"][1]["receipt"] is None
        assert report["cases"][0]["receipt"] and report["total"] == 1525
        assert list(report["reviews"].values())[0]["outcome"] == "confirmed"
        mobile.click("#dispute")
        expect(mobile.locator("#resolution")).to_contain_text("lock retained")
        expect(mobile.locator("#badge")).to_have_text("Outgoing locked")
        mobile.click("#send")
        expect(mobile.locator("#list button")).to_have_count(3)
        expect(mobile.locator("#total")).to_have_text("1 posted · $1,500")
        print("PASS: confirmed release, disputed lock retained and case file reconciled")
        browser.close()


if __name__ == "__main__":
    check(sys.argv[1])
