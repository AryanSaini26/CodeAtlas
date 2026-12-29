"""Run the standalone viewer through Chromium with Playwright installed."""

import functools
import http.server
import json
import os
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


handler = functools.partial(
    Quiet, directory=str(Path(__file__).resolve().parents[2] / "docs" / "origin")
)
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"), headless=True)
    for width in [1440, 390, 320, 768]:
        context = b.new_context(viewport={"width": width, "height": 960}, accept_downloads=True)
        page = context.new_page()
        page.set_default_timeout(8000)
        msgs = []
        page.on("pageerror", lambda e: msgs.append(str(e)))
        page.on("console", lambda m: msgs.append(m.text) if m.type == "error" else None)
        page.goto(f"http://127.0.0.1:{server.server_port}/")

        def check(tag):
            over = page.evaluate("document.documentElement.scrollWidth-innerWidth")
            if over:
                print(width, tag, over)
            assert over <= 1, (width, tag, over)
            assert not msgs, str(msgs)

        check("first")
        assert "checkout won" in page.locator("#verdict").inner_text()
        page.locator("#try").click()
        assert "exercised" in page.locator("#verdict").inner_text()
        page.locator("#rows summary").first.click()
        check("expanded")
        with page.expect_download() as dl:
            page.locator("#handoff").click()
        assert json.loads(Path(dl.value.path()).read_text()) == {
            "schema": "stratum.origin.v1",
            "release": "v2",
            "attempt": 1,
            "matched": 2,
            "mismatched": 0,
            "unknown": 0,
            "verdict": "match",
        }
        with page.expect_download() as saved:
            page.locator("#save").click()
        page.locator("[data-sample=unseen]").click()
        assert "incomplete" in page.locator("#verdict").inner_text()
        page.locator("#plan").click()
        assert "lost" in page.locator("#verdict").inner_text()
        page.locator("#gpu").uncheck()
        page.locator("#cuda").select_option(value="dynamic")
        check("plan")
        page.locator("#try").click()
        assert "All checks" in page.locator("#verdict").inner_text()
        with page.expect_download() as dl:
            page.locator("#save").click()
        page.locator("#file").set_input_files(dl.value.path())
        page.locator("#close").wait_for()
        check("uploaded-plan")
        page.locator("#close").click()
        page.locator("#file").set_input_files(saved.value.path())
        page.locator("#close").wait_for()
        check("file")
        page.locator("#file").set_input_files(
            dict(name="bad.json", mimeType="application/json", buffer=b'{"release":"<img src=1>"}')
        )
        page.locator("#error").wait_for()
        check("invalid")
        page.locator("#file").set_input_files(
            dict(name="null.json", mimeType="application/json", buffer=b"null")
        )
        page.locator("#error").wait_for()
        assert "Origins match" in page.locator("#verdict").inner_text()
        page.locator("#close").click()
        page.locator("#method details").last.locator("summary").click()
        check("instructions")
        print(width, "passed")
        context.close()
    b.close()
server.shutdown()
