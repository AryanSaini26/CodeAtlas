"""Exercise local captures, comparison, downloads and keyboard use on a loopback server."""

import json
import os
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1] / "docs" / "runtime"


@contextmanager
def serve():
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(SITE))) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join()


def main():
    with serve() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        for width in (320, 390, 768, 1024, 1440):
            page = browser.new_page(
                viewport={"width": width, "height": 900}, reduced_motion="reduce"
            )
            page.set_default_timeout(5000)
            errors, requests = [], []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            page.on("request", lambda req: requests.append(req.url))
            page.goto(url)
            page.evaluate("document.fonts.ready")
            if os.environ.get("STRATUM_SNAP"):
                page.screenshot(path=f"{os.environ['STRATUM_SNAP']}/{width}.png")
            finding = page.locator("#finding")
            expect(finding).to_have_text("The runs disagree")
            expect(page.locator(".measurement")).to_have_count(4)

            def fits():
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width

            fits()
            page.locator("#limit").press("End")
            expect(finding).to_have_text("Within budget")
            page.get_by_text("Windows x64", exact=False).filter(
                has=page.locator("input")
            ).last.click()
            expect(finding).to_have_text("Missing evidence")
            page.locator("[value=Windows-x86_64]").uncheck()
            page.locator("[value=p95]").check()
            expect(page.locator("#unit")).to_have_text("p95 in ms")
            page.locator("#limit").press("Home")
            page.locator(".measurement").last.press("Enter")
            expect(page.locator("#select")).to_be_focused()
            expect(page.locator("#select")).to_have_value("3")
            page.locator("#pair").press("Home")
            expect(page.locator("#pairValue")).to_have_text("Pair 1 of 60")
            page.locator(".inspect summary").nth(1).click()
            expect(page.locator("#evidence")).to_contain_text("Extension SHA-256")
            fits()
            with page.expect_download() as d:
                page.locator("#save").click()
            raw = Path(d.value.path()).read_text(encoding="utf8")
            assert json.loads(raw) == json.loads((HERE / "run-2.json").read_text(encoding="utf8"))
            with page.expect_download() as d:
                page.locator("#download").click()
            assert "Recorded Stratum example" in Path(d.value.path()).read_text(encoding="utf8")
            requests.clear()

            def upload(text):
                page.locator("#input").set_input_files(
                    dict(name="local.json", mimeType="application/json", buffer=text.encode("utf8"))
                )

            upload(raw)
            expect(page.locator("#source")).to_contain_text("Local captures")
            expect(page.locator(".measurement")).to_have_count(2)
            measurements = json.loads(raw)
            measurements["checks"][0]["max_error"] = 1
            upload(json.dumps(measurements))
            expect(finding).to_have_text("Outputs differ")
            upload('{"cpu":"a","cpu":"b"}')
            expect(page.locator("#error")).to_contain_text("Repeated JSON")
            upload(raw.replace("Linux-x86_64", "<img src=x>"))
            expect(page.locator("#error")).to_contain_text("Invalid runtime capture")
            expect(finding).to_have_text("Outputs differ")
            fits()
            page.locator("#reset").click()
            expect(page.locator("#source")).to_contain_text("Recorded example")
            page.locator("[value=median]").check()
            limit = page.locator("#limit")
            limit.press("Home")
            for _ in range(29):
                limit.press("ArrowRight")
            expect(finding).to_have_text("The runs disagree")
            limit.press("ArrowRight")
            expect(finding).to_have_text("Within budget")
            expect(finding).to_be_in_viewport()
            expect(limit).to_be_focused()
            limit.press("Home")
            for _ in range(10):
                limit.press("ArrowRight")
            page.locator("#study").click()
            expect(finding).to_have_text("Retest on an idle machine")
            expect(page.locator("#reason")).to_contain_text("6 of 16")
            expect(page.locator("#controlReport")).to_contain_text("4 of 16 upgrade")
            fits()
            page.locator("#reset").click()
            assert not errors, errors
            assert not requests, requests
            print(f"Chromium {width}px passed")
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
