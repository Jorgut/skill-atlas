"""Explicit, loopback-only proof of concept for live read-only CLI evidence.

No arbitrary commands or caller-supplied paths. Run from a trusted checkout.
"""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import hmac
import json
from pathlib import Path
import secrets
import subprocess
import sys

HERE = Path(__file__).resolve().parent
CLI = HERE.parents[1] / "scripts" / "skill_atlas.py"
MAX_REPORT = 8 * 1024 * 1024
PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Skill Atlas · Local evidence bridge</title><style>
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#17191c;color:#f1f0eb;font:15px/1.6 system-ui,sans-serif}main{max-width:950px;margin:auto;padding:24px}h1{font-size:clamp(28px,5vw,42px);letter-spacing:-.04em}button{font:inherit;color:inherit;background:#29344d;border:1px solid #5686f5;padding:12px 16px;border-radius:8px;cursor:pointer}button:focus-visible{outline:2px solid #9bb7ff;outline-offset:3px}section{background:#202328;border:1px solid #353a42;border-radius:12px;padding:16px;margin:12px 0;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere}small,footer{color:#afb6c2}footer{margin-top:32px}
</style></head><body><main><small>SKILL ATLAS / LOCAL EVIDENCE BRIDGE · EXPERIMENT</small><h1>Review your environment</h1><p>Explicitly collect three read-only CLI reports for the project and home scope selected at launch. No agent is started. No changes are made to your project.</p><button id="collect">Collect local evidence</button> <button id="clear">Clear display</button><p id="status" role="status">Not collected.</p><div id="reports"></div><footer>© 2026 Altankhuu JORGUTYN · Skill Atlas · MIT License. Stop the terminal process when finished.</footer></main><script nonce="__NONCE__">
"use strict";
const token=location.hash.slice(1);
history.replaceState(null,"",location.pathname);
const $=id=>document.getElementById(id);
let generation=0;
function show(name,report){const box=document.createElement("section"),title=document.createElement("h2"),pre=document.createElement("pre");title.textContent=name;pre.textContent=JSON.stringify(report,null,2);box.append(title,pre);$("reports").append(box)}
$("collect").onclick=async()=>{const id=++generation;$("collect").disabled=true;$("reports").replaceChildren();$("status").textContent="Collecting explicitly requested local reports…";try{const res=await fetch("/api/snapshot",{method:"POST",headers:{"X-Atlas-Token":token},cache:"no-store",credentials:"omit"});if(!res.ok)throw Error("Request failed ("+res.status+")");const data=await res.json();if(id!==generation)return;for(const [name,entry] of Object.entries(data.reports))show(name,entry);$("status").textContent="Snapshot returned. Inspect individual report status; no runtime loading claim."}catch(e){if(id===generation)$("status").textContent=e.message+"; relaunch with the terminal URL if authorization expired."}finally{$("collect").disabled=false}};
$("clear").onclick=()=>{generation++;$("reports").replaceChildren();$("status").textContent="Display cleared."};
</script></body></html>"""

def collect(home, project):
    # Scope comes from explicit startup arguments, never from an HTTP request.
    commands = {
        "environment": ["agents", "scan", "--home", str(home), "--project", str(project)],
        "projects": ["projects", "audit", "--project", str(project)],
        "git": ["sync", "summary", "--project", str(project)],
    }
    result = {}
    for name, args in commands.items():
        try:
            run = subprocess.run([sys.executable, str(CLI), *args, "--format", "json"],
                                 cwd=CLI.parent.parent, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, timeout=30, check=True)
            if len(run.stdout) > MAX_REPORT:
                raise ValueError("report too large")
            result[name] = {"status": "ok", "report": json.loads(run.stdout)}
        except (OSError, ValueError, subprocess.SubprocessError):
            # Do not expose arbitrary stderr, which can contain sensitive paths.
            result[name] = {"status": "unavailable", "reason": "CLI report failed, timed out or exceeded size limit."}
    return {"reports": result}

class Server(HTTPServer):
    def __init__(self, home, project):
        self.home = Path(home).resolve(strict=True)
        self.project = Path(project).resolve(strict=True)
        if not self.home.is_dir() or not self.project.is_dir():
            raise ValueError("Home and project must be directories")
        self.token = secrets.token_urlsafe(32)
        self.nonce = secrets.token_urlsafe(24)
        super().__init__(("127.0.0.1", 0), Handler)
        self.authority = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.authority}"

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(8)
        return sock, addr

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'nonce-" + self.server.nonce + "'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def deny(self, status):
        self.reply(status, b'{"error":"Request rejected"}')

    def valid_host(self):
        return self.headers.get_all("Host") == [self.server.authority]

    def do_GET(self):
        if not self.valid_host():
            return self.deny(403)
        if self.path != "/":
            return self.deny(404)
        self.reply(200, PAGE.replace("__NONCE__", self.server.nonce).encode(), "text/html; charset=utf-8")

    def do_POST(self):
        if not self.valid_host() or self.headers.get_all("Origin") != [self.server.origin]:
            return self.deny(403)
        supplied = self.headers.get_all("X-Atlas-Token") or []
        if len(supplied) != 1 or not hmac.compare_digest(supplied[0].encode(), self.server.token.encode()):
            return self.deny(403)
        if self.path != "/api/snapshot":
            return self.deny(404)
        if self.headers.get("Transfer-Encoding") is not None or self.headers.get_all("Content-Length") not in (None, ["0"]):
            return self.deny(400)
        self.reply(200, json.dumps(collect(self.server.home, self.server.project)).encode())

    def do_OPTIONS(self):
        self.deny(403)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--project", required=True, type=Path)
    args = parser.parse_args()
    with Server(args.home, args.project) as server:
        print("Local-only session; open this URL yourself. Do not share it.", flush=True)
        print(server.origin + "/#" + server.token, flush=True)
        print("Press Ctrl+C to stop. Scans occur only on explicit request.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
