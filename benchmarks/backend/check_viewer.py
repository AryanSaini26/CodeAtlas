"""Offline smoke test. Install Playwright and a browser separately."""

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = (Path(__file__).resolve().parents[2] / "docs/coverage/index.html").as_uri()


def test_report() -> dict[str, object]:
    return {
        "schema": "stratum.backend-diff.v1",
        "refs": {"base": "a" * 40, "peer": "b" * 40, "head": "c" * 40},
        "backends": {"cuda": []},
        "runs": {"cuda": {"run": "build", "missing": [], "interrupted": False}},
        "environment": "gpu",
        "rows": [
            dict(
                backend="cuda",
                node=f"test_name.py::test_name[{i}]",
                lines={"base": None, "peer": 4, "head": 6},
                markers={"base": [], "peer": [], "head": []},
                states={"base": "absent", "peer": "eligible", "head": "eligible"},
                history=["passed"],
                result="passed",
                action="observed",
            )
            for i in range(41)
        ],
    }


def main() -> None:
    with sync_playwright() as pw:
        engine = os.getenv("BROWSER", "chromium")
        browser = getattr(pw, engine).launch(executable_path=os.getenv("BROWSER_BIN"))
        for width in (1440, 820, 660, 390, 320):
            page = browser.new_page(viewport={"width": width, "height": 970})
            page.set_default_timeout(4000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda r: errors.append(r.url) if r.url.startswith("http") else None)
            page.goto(URL)
            assert "moves back" in page.inner_text("#verdict")
            assert page.locator("#list tr").count() == 4
            assert page.locator("[data-changed]").count() == 2
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if os.getenv("SCREENSHOTS"):
                page.screenshot(
                    path=f"{os.environ['SCREENSHOTS']}/{engine}-{width}.png", full_page=True
                )
            if os.getenv("AXE"):
                page.add_script_tag(path=os.environ["AXE"])
                issues = page.evaluate(
                    "axe.run().then(r=>r.violations.map(v=>[v.id,v.nodes.map(n=>n.target)]))"
                )
                print("Accessibility", width, issues, flush=True)
                assert not issues
            page.locator("#list summary").first.press("Enter")
            assert page.locator("details[open] a").first.get_attribute("href").endswith("#L113")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.check("#only")
            assert page.locator("#list tr").count() == 2
            page.get_by_role("button", name="Python").click()
            assert page.is_visible("#empty")
            page.select_option("#step", "before")
            assert page.locator("#list tr").count() == 1
            page.get_by_role("button", name="Rust").click()
            assert "inherits" in page.inner_text("#verdict")
            with page.expect_download() as event:
                page.click("#save")
            assert "skip" in event.value.path().read_text()

            def load(d: object) -> None:
                page.set_input_files(
                    "#file",
                    {
                        "name": "report.json",
                        "mimeType": "application/json",
                        "buffer": json.dumps(d).encode(),
                    },
                )

            load(test_report())
            page.wait_for_selector("#reset")
            assert "41 tests" in page.inner_text("#verdict")
            page.click("#next")
            assert page.locator("#list tr").count() == 1
            page.click("#prev")
            page.select_option("#against", "peer")
            assert "No change" in page.inner_text("#verdict")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            load({"schema": "invalid"})
            page.wait_for_selector("#error")
            assert "No change" in page.inner_text("#verdict")
            page.click("#reset")
            assert "moves back" in page.inner_text("#verdict")
            load(
                {
                    "schema": "stratum.merge-contracts.v1",
                    "refs": test_report()["refs"],
                    "warnings": [
                        dict(
                            api="fetch.records",
                            before="tuple[str,int]",
                            after="Record",
                            caller="report.py",
                            producer="fetch.py",
                            line=2,
                            definition=1,
                            consumer_parent="base",
                            producer_parent="peer",
                            width=2,
                        )
                    ],
                }
            )
            page.wait_for_selector("#contract")
            assert "unpacks 2" in page.inner_text("#findings")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.click("#back")
            assert page.is_visible("#app")
            assert not errors, errors
            page.close()
            print(engine, width, "passed", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
