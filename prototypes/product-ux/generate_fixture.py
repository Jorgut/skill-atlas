"""Generate actual CLI JSON for an isolated synthetic test environment."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "scripts" / "skill_atlas.py"

def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: generate_fixture.py OUTPUT_DIR")
    output = Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="atlas-ux-fixture-") as tmp:
        base = Path(tmp)
        home = base / "home"
        home.mkdir()
        (home / ".codex").mkdir()
        (home / ".codex" / "AGENTS.md").write_text("Synthetic fixture rule\n")
        projects = []
        env = dict(os.environ)
        for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "OPENCODE_CONFIG_DIR", "DSH_HOME", "WORKBUDDY_HOME", "KIMI_CODE_HOME", "XDG_CONFIG_HOME", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            env.pop(key, None)
        env.update(HOME=str(home), USERPROFILE=str(home), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        for name in ("alpha", "beta"):
            p = base / name / "demo"
            p.mkdir(parents=True)
            subprocess.run(["git", "init", "-q", str(p)], check=True, env=env)
            subprocess.run(["git", "-C", str(p), "remote", "add", "origin", "https://example.invalid/demo.git"], check=True, env=env)
            (p / "AGENTS.md").write_text("Synthetic rule " + name + "\n")
            subprocess.run(["git", "-C", str(p), "add", "AGENTS.md"], check=True, env=env)
            subprocess.run(["git", "-C", str(p), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "Fixture"], check=True, env=env)
            projects.append(p)
        def run(args):
            return json.loads(subprocess.check_output([sys.executable, str(CLI), *args, "--format", "json"], cwd=ROOT, env=env, text=True))
        # Explicit write ONLY inside a disposable test checkout.
        run(["message", "send", "--project", str(projects[0]), "--task", "demo", "--from", "Fixture", "--to", "Codex", "--summary", "Synthetic review request", "--requires-approval"])
        exports = {
            "agents.json": run(["agents", "scan", "--home", str(home), "--project", str(projects[0])]),
            "projects.json": run(["projects", "audit", "--project", str(projects[0]), "--project", str(projects[1])]),
            "sync.json": run(["sync", "summary", "--project", str(projects[0])]),
            "inbox.json": run(["message", "inbox", "--project", str(projects[0]), "--task", "demo", "--agent", "Codex"]),
        }
        for name, result in exports.items():
            (output / name).write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("Generated four reports from the real CLI in a synthetic temporary environment:", output)

if __name__ == "__main__":
    main()
