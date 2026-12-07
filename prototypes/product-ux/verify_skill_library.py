"""Verify the Skill Library using actual CLI output from temporary fixtures."""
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
    with tempfile.TemporaryDirectory(prefix="atlas-skill-library-") as tmp:
        base = Path(tmp)
        home = base / "home"
        home.mkdir()
        roots = [home / ".codex" / "skills", home / ".claude" / "skills"]
        for root in roots:
            root.mkdir(parents=True)
            skill = root / "fixture-alpha"
            skill.mkdir()
            (skill / "SKILL.md").write_text("---\nname: fixture-alpha\ndescription: Synthetic inventory evidence\n---\n# Fixture\n")
        link = roots[0] / "alias-alpha"
        link.symlink_to(roots[1] / "fixture-alpha", target_is_directory=True)
        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
        env.pop("KIMI_CODE_HOME", None)
        args = [part for root in roots for part in ("--root", str(root))]
        def report(action, filename):
            value = json.loads(subprocess.check_output([sys.executable, str(CLI), "manage", action, *args, "--format", "json"], env=env, text=True))
            path = base / filename
            path.write_text(json.dumps(value))
            return path, value
        inventory, data = report("scan", "skills.json")
        plan, dedupe = report("dedupe", "dedupe.json")
        assert len(data) >= 2 and any(r["name"] == "fixture-alpha" for r in data)
        assert any(r["is_symlink"] for r in data), "CLI fixture must expose symlink evidence"
        assert any(r["name"] == "fixture-alpha" and r["physical_targets"] == 2 for r in dedupe["duplicates"])
        empty = base / "empty.json"
        empty.write_text("[]")
        invalid = base / "bad.json"
        invalid.write_text('{"unknown": true}')
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for width in (390, 1440):
                page = browser.new_page(viewport={"width":width,"height":900})
                errors, remote = [], []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: remote.append(r.url) if r.url.startswith(("http:", "https:")) else None)
                page.goto((HERE / "skill-library.html").as_uri())
                expect(page.locator("#status")).to_contain_text("No inventory imported")
                page.locator("#inventory").set_input_files(str(inventory))
                expect(page.locator("#status")).to_contain_text("skills.json imported")
                expect(page.locator("#count")).to_have_text(f"{len(data)} of {len(data)} records")
                page.locator("#records details summary").first.click()
                expect(page.locator("#records details[open]")).to_contain_text("local_sha256")
                page.locator("#duplicates").select_option("duplicate")
                expect(page.locator("#records")).to_contain_text("not proof of physical duplicates")
                page.locator("#duplicates").select_option("symlink")
                expect(page.locator("#records details")).to_have_count(sum(r["is_symlink"] for r in data))
                page.locator("#duplicates").select_option("all")
                page.locator("#root").select_option(data[0]["root_class"])
                expect(page.locator("#records details")).to_have_count(sum(r["root_class"] == data[0]["root_class"] for r in data))
                page.locator("#root").select_option("")
                page.locator("#search").fill("unmatched-fixture-010")
                expect(page.locator("#records")).to_contain_text("No matching records")
                page.locator("#search").fill("")
                page.locator("#plan").set_input_files(str(plan))
                expect(page.locator("#plans")).to_contain_text("Reported physical targets: 2")
                page.locator("#inventory").set_input_files(str(invalid))
                expect(page.locator("#status")).to_contain_text("previous evidence retained")
                expect(page.locator("#records")).to_contain_text("fixture-alpha")
                page.locator("#inventory").set_input_files(str(empty))
                expect(page.locator("#records")).to_contain_text("Imported inventory contains no records")
                page.locator("#clear").click()
                expect(page.locator("#status")).to_have_text("All evidence cleared.")
                expect(page.locator("#plans")).to_contain_text("Not imported")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal overflow"
                assert not errors, errors
                assert not remote, remote
                page.close()
                print(f"PASS: Skill Library real CLI inventory/dedupe, {width}px, no network")
            browser.close()

if __name__ == "__main__":
    main()
