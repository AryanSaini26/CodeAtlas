"""Optional local browser check. Use Playwright with one or more installed browsers."""

import os
import sys
from pathlib import Path

from playwright.sync_api import Browser, sync_playwright

SITE = Path(__file__).resolve().parents[2] / "docs" / "workarounds"
POLICY = Path(__file__).resolve().with_name("policy.json")


def exercise(browser: Browser) -> None:
    page = browser.new_page()
    page.set_default_timeout(7000)
    errors = []
    requests = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: requests.append(request.url))
    page.goto((SITE / "index.html").as_uri())
    assert page.locator("#verdict").inner_text() == "Ready for review"
    for width in [320, 390, 720, 820, 1024, 1440]:
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#switch").click()
        assert page.locator("#verdict").inner_text() == "Keep the cap"
        assert page.locator("#path").input_value() == "1"
        assert page.locator(".result").all_inner_texts() == ["Together", "Split", "Missing"]
        page.locator('[data-trial="2"]').click()
        page.locator("#path").select_option("0")
        assert page.locator(".result").all_inner_texts() == ["Together", "Split", "Together"]
        page.locator("#scenario").select_option("locked")
        assert page.locator(".result").all_inner_texts() == ["Together", "Split", "Check"]
        page.locator("#scenario").select_option("unrelated")
        assert page.locator("#verdict").inner_text() == "Keep the cap"
        page.locator("#switch").click()
    with page.expect_download() as download:
        page.locator("#download").click()
    page.locator("#file").set_input_files(download.value.path())
    page.wait_for_function('document.getElementById("scenario").value === "local"')
    page.locator("#file").set_input_files(POLICY)
    page.wait_for_selector("#error")
    assert page.locator("#scenario").input_value() == "local"
    assert not [url for url in requests if url.startswith(("https:", "http:"))]
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        for engine in sys.argv[1:] or ["chromium"]:
            browser_type = getattr(playwright, engine)
            browser = browser_type.launch(executable_path=os.getenv(engine.upper() + "_PATH"))
            exercise(browser)
            browser.close()
            print(f"{engine}: viewer, six widths, local report and invalid file passed")
