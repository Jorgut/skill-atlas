"""Exercise real CLI-produced reports in a local-file browser session."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect

HERE = Path(__file__).resolve().parent

def main():
    with tempfile.TemporaryDirectory(prefix="atlas-ux-validation-") as tmp:
        target = Path(tmp)
        subprocess.run([sys.executable, str(HERE / "generate_fixture.py"), str(target)], check=True)
        invalid = target / "invalid.json"
        invalid.write_text('{"schema_version": 999}')
        files = [target / f for f in ("agents.json", "projects.json", "sync.json", "inbox.json")]
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for width in (390, 1440):
                page = browser.new_page(viewport={"width": width, "height": 900})
                errors, remote = [], []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: remote.append(r.url) if r.url.startswith(("http:", "https:")) else None)
                page.goto((HERE / "index.html").as_uri())
                expect(page.locator("#content")).to_contain_text("Not imported")
                page.locator("#files").set_input_files([str(f) for f in files])
                expect(page.locator("#status")).to_contain_text("inbox.json: inbox imported")
                expect(page.locator("#content")).to_contain_text("agents.json")
                expect(page.locator("#content")).to_contain_text("Configured does not mean loaded or running")
                page.locator("#filter").fill("this-filter-matches-no-record-0192")
                expect(page.locator("#content")).to_contain_text("No matching records")
                page.locator("#filter").fill("")
                page.get_by_role("button", name="Atlas", exact=True).click()
                expect(page.locator("#content")).to_contain_text("projects.json")
                expect(page.locator("#content")).to_contain_text("git-remote:example.invalid/demo")
                page.get_by_role("button", name="Orchestration").click()
                expect(page.locator("#content")).to_contain_text("sync.json")
                expect(page.locator("#content")).to_contain_text("inbox.json")
                expect(page.locator("#content")).to_contain_text("Synthetic review request")
                expect(page.locator("#content")).to_contain_text("Queued is not delivered")
                page.locator("#files").set_input_files(str(invalid))
                expect(page.locator("#status")).to_contain_text("rejected")
                expect(page.locator("#content")).to_contain_text("inbox.json")
                page.get_by_role("button", name="Clear all").click()
                expect(page.locator("#status")).to_contain_text("All reports cleared")
                expect(page.locator("#content")).not_to_contain_text("Synthetic review request")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal overflow"
                assert not errors, errors
                assert not remote, remote
                page.close()
                print(f"PASS: local file viewer, actual CLI fixtures, {width}px, no network")
            browser.close()

if __name__ == "__main__":
    main()
