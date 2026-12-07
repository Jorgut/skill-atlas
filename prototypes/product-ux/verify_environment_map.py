"""Validate the map with real CLI evidence from a disposable home."""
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
    with tempfile.TemporaryDirectory(prefix="atlas-map-") as tmp:
        base = Path(tmp)
        home = base / "home"
        home.mkdir()
        project = base / "project"
        project.mkdir()
        (project / "AGENTS.md").write_text("Fixture project rule")
        for folder, file in [(".codex", "AGENTS.md"), (".cursor", "rules")]:
            p = home / folder
            p.mkdir()
            (p / file).write_text("Fixture")
        for folder, version in [(".codex/skills", "0.1.0"), (".agents/skills", "0.2.0")]:
            p = home / folder / "skill-atlas"
            p.mkdir(parents=True)
            (p / "skill.json").write_text(json.dumps({"version": version}))
        env = dict(os.environ)
        for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "OPENCODE_CONFIG_DIR", "DSH_HOME", "WORKBUDDY_HOME", "KIMI_CODE_HOME", "XDG_CONFIG_HOME"):
            env.pop(key, None)
        env.update(HOME=str(home), USERPROFILE=str(home), PATH=os.defpath)
        report = json.loads(subprocess.check_output([sys.executable, str(CLI), "agents", "scan", "--home", str(home), "--project", str(project), "--format", "json"], env=env, text=True))
        assert report["summary"]["version_mismatch"] is True
        assert report["shared_skill_roots"], "Fixture should produce shared root evidence"
        assert any(t["id"] == "codex" and t["level"] == "configured" for t in report["tools"])
        file = base / "agents.json"
        file.write_text(json.dumps(report))
        bad = base / "bad.json"
        bad.write_text('{"schema_version": 99}')
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for width in (390, 1440):
                page = browser.new_page(viewport={"width": width, "height": 900})
                errors, remote = [], []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: remote.append(r.url) if r.url.startswith(("http:", "https:")) else None)
                page.goto((HERE / "environment-map.html").as_uri())
                expect(page.locator("#status")).to_contain_text("No report imported")
                expect(page.locator("footer")).to_contain_text("© 2026 Altankhuu JORGUTYN")
                page.locator("#file").set_input_files(str(file))
                expect(page.locator("#status")).to_have_text("agents.json imported")
                expect(page.locator("#copies")).to_contain_text("0.1.0")
                expect(page.locator("#copies")).to_contain_text("0.2.0")
                expect(page.locator("#graph svg")).to_be_visible()
                expected = sum(1 for t in report["tools"] for k in ("roots", "instruction_entries", "project_rules", "skill_roots") for r in t[k] if r["exists"]) + sum(len(set(r["tools"])) for r in report["shared_skill_roots"])
                expect(page.locator("#graph [data-edge-kind]")).to_have_count(expected)
                page.locator("#search").fill("Codex")
                node = page.locator("#nodes button").filter(has_text="tool · Codex")
                node.first.focus()
                node.first.press("Enter")
                expect(page.locator("#detail")).to_contain_text("File-evidence level: configured")
                expect(page.locator("#detail")).to_contain_text("No runtime loading")
                page.locator("#search").fill("")
                page.locator("#kind").select_option("shared-root")
                expect(page.locator("#graph [data-edge-kind]")).to_have_count(sum(len(set(r["tools"])) for r in report["shared_skill_roots"]))
                page.locator("#kind").select_option("")
                page.locator("#level").select_option("not-detected")
                expect(page.locator("#nodes button").first).to_be_visible()
                page.locator("#search").fill("zzzz-no-match")
                expect(page.locator("#graph")).to_contain_text("No matching evidence nodes")
                page.locator("#file").set_input_files(str(bad))
                expect(page.locator("#status")).to_contain_text("previous evidence retained")
                expect(page.locator("#copies")).to_contain_text("0.1.0")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal overflow"
                page.locator("#clear").click()
                expect(page.locator("#result")).to_be_hidden()
                expect(page.locator("#copies")).to_be_empty()
                assert not errors, errors
                assert not remote, remote
                page.close()
                print(f"PASS: actual CLI relationship map, {width}px, no network")
            browser.close()

if __name__ == "__main__":
    main()
