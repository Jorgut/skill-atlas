"""Exercise the project workspace using real CLI audit/sync fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect

HERE = Path(__file__).resolve().parent
CLI = HERE.parents[1] / "scripts" / "skill_atlas.py"

def main():
    with tempfile.TemporaryDirectory(prefix="atlas-project-workspace-") as tmp:
        base = Path(tmp)
        home = base / "home"
        home.mkdir()
        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            env.pop(key, None)
        def git(p, *args):
            subprocess.run(["git", "-C", str(p), *args], env=env, check=True, stdout=subprocess.DEVNULL)
        def checkout(path, text):
            p = base / path
            p.mkdir(parents=True)
            git(p, "init", "-q")
            git(p, "remote", "add", "origin", "https://example.invalid/widgets.git")
            (p / "AGENTS.md").write_text(text)
            (p / "CONTEXT.md").write_text("Identical fixture context")
            git(p, "add", ".")
            git(p, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
            return p
        a = checkout("alpha/widgets", "Synthetic A")
        b = checkout("beta/widgets", "Synthetic B")
        c = checkout("other/widgets", "Unmatched summary")
        for name in ("one/sample", "two/sample"):
            p = base / name
            p.mkdir(parents=True)
            (p / "AGENTS.md").write_text(name)
            (p / "CONTEXT.md").write_text("Same context")
        nested = a / "nested"
        nested.mkdir()
        (nested / "AGENTS.md").write_text("Nested fixture")
        (nested / "CONTEXT.md").write_text("Nested context")
        (a / "dirty.txt").write_text("untracked")
        def report(args, name):
            data = json.loads(subprocess.check_output([sys.executable, str(CLI), *args, "--format", "json"], env=env, text=True))
            f = base / name
            f.write_text(json.dumps(data))
            return f, data
        paths = [a,b,base/"one/sample",base/"two/sample",nested]
        audit, data = report(["projects","audit",*[v for p in paths for v in ("--project",str(p))]], "audit.json")
        sync_a, sa = report(["sync","summary","--project",str(a)], "sync-a.json")
        sync_c, sc = report(["sync","summary","--project",str(c)], "sync-unmatched.json")
        assert data["summary"]["duplicate_groups"] == 2
        assert data["summary"]["nested_pairs"] >= 1
        assert {g["evidence"] for g in data["duplicate_groups"]} == {"git-remote","directory-name"}
        assert sa["dirty"] >= 1
        bad = base / "bad.json"
        bad.write_text('{"schema_version":99}')
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for width in (390,1440):
                page = browser.new_page(viewport={"width":width,"height":900})
                errors, remote = [], []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: remote.append(r.url) if r.url.startswith(("http:","https:")) else None)
                page.goto((HERE/"project-workspace.html").as_uri())
                expect(page.locator("#status")).to_have_text("No reports imported.")
                page.locator("#audit").set_input_files(str(audit))
                expect(page.locator("#status")).to_have_text("audit.json imported")
                expect(page.locator("#count")).to_have_text("5 of 5 projects")
                page.locator("#groups details summary").first.press("Enter")
                expect(page.locator("#groups details[open]")).to_contain_text("Canonical candidate (not authority)")
                expect(page.locator("#groups")).to_contain_text("SHA-256 prefix")
                expect(page.locator("#nested")).to_contain_text("contains")
                page.locator("#filter").select_option("divergent")
                expect(page.locator("#count")).to_have_text("4 of 5 projects")
                page.locator("#filter").select_option("")
                page.locator("#sync").set_input_files([str(sync_a),str(sync_c)])
                expect(page.locator("#status")).to_contain_text("sync-unmatched.json imported")
                page.locator("#filter").select_option("sync")
                expect(page.locator("#count")).to_have_text("1 of 5 projects")
                page.locator("#projects details summary").click()
                expect(page.locator("#projects details[open]")).to_contain_text("sync-a.json")
                expect(page.locator("#projects details[open]")).to_contain_text("SHA-256:")
                expect(page.locator("#projects")).not_to_contain_text("sync-unmatched.json")
                expect(page.locator("#summaries")).to_contain_text("sync-unmatched.json")
                page.locator("#filter").select_option("")
                page.locator("#search").fill("no-project-009")
                expect(page.locator("#projects")).to_contain_text("No matching projects")
                page.locator("#audit").set_input_files(str(bad))
                expect(page.locator("#status")).to_contain_text("previous evidence retained")
                expect(page.locator("#scope")).to_contain_text("audit.json")
                page.locator("#search").fill("")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal overflow"
                page.locator("#clear").click()
                expect(page.locator("#result")).to_be_hidden()
                expect(page.locator("#summaries")).to_contain_text("No Git summaries imported")
                expect(page.locator("#projects")).to_be_empty()
                assert not errors, errors
                assert not remote, remote
                page.close()
                print(f"PASS: actual CLI project audit and exact-path sync, {width}px, no network")
            browser.close()

if __name__ == "__main__":
    main()
