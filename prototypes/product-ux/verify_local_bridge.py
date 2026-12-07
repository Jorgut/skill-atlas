"""Exercise real CLI collection and local bridge authorization."""
import http.client
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import urllib.parse
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect
from local_bridge import Server

def main():
    with tempfile.TemporaryDirectory(prefix="atlas-bridge-") as tmp:
        root = Path(tmp)
        home = root / "home"
        project = root / "project"
        home.mkdir()
        project.mkdir()
        (home / ".codex").mkdir()
        (home / ".codex" / "AGENTS.md").write_text("Fixture")
        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        for key in ("CODEX_HOME","CLAUDE_CONFIG_DIR","OPENCODE_CONFIG_DIR","DSH_HOME","WORKBUDDY_HOME","KIMI_CODE_HOME","XDG_CONFIG_HOME","GIT_DIR","GIT_WORK_TREE","GIT_INDEX_FILE"):
            env.pop(key,None)
        def git(*args):
            subprocess.run(["git","-C",str(project),*args],check=True,env=env,stdout=subprocess.DEVNULL)
        git("init","-q")
        (project/"AGENTS.md").write_text("Synthetic fixture")
        git("add",".")
        git("-c","user.name=Fixture","-c","user.email=fixture@example.invalid","commit","-qm","fixture")
        (project/"dirty.txt").write_text("fixture")
        # Preserve the actual browser cache location while isolating the CLI home.
        env["PLAYWRIGHT_BROWSERS_PATH"] = os.environ.get(
            "PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".cache" / "ms-playwright")
        )
        with patch.dict(os.environ,env,clear=True), Server(home,project) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                def req(method,path,headers=None,body=None):
                    conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=120)
                    try:
                        conn.request(method,path,body=body,headers=headers or {})
                        response=conn.getresponse()
                        return response.status,response.read(),dict(response.getheaders())
                    finally:
                        conn.close()
                auth={"Origin":server.origin,"X-Atlas-Token":server.token}
                code,body,headers=req("GET","/")
                assert code==200 and str(project).encode() not in body and server.token.encode() not in body
                assert headers["Cache-Control"]=="no-store" and headers["X-Frame-Options"]=="DENY"
                assert req("GET","/api/snapshot")[0]==404
                assert req("POST","/api/snapshot")[0]==403
                assert req("POST","/api/snapshot",{**auth,"X-Atlas-Token":"wrong"})[0]==403
                assert req("POST","/api/snapshot",{**auth,"Origin":"https://example.invalid"})[0]==403
                assert req("POST","/api/snapshot",{**auth,"Host":"attacker.invalid"})[0]==403
                assert req("POST","/api/snapshot?project=/",{**auth})[0]==404
                assert req("POST","/api/snapshot",auth,b"x")[0]==400
                assert req("OPTIONS","/api/snapshot",auth)[0]==403
                status,body,headers=req("POST","/api/snapshot",auth)
                assert status==200 and "Access-Control-Allow-Origin" not in headers
                reports=json.loads(body)["reports"]
                assert all(r["status"]=="ok" for r in reports.values()),reports
                assert reports["git"]["report"]["dirty"]>=1
                assert reports["projects"]["report"]["summary"]["projects"]==1
                assert any(t["id"]=="codex" and t["level"]=="configured" for t in reports["environment"]["report"]["tools"])
                with sync_playwright() as p:
                    browser=p.chromium.launch()
                    for width in (390,1440):
                        page=browser.new_page(viewport={"width":width,"height":900})
                        remote=[]
                        page.on("request",lambda r:remote.append(r.url) if urllib.parse.urlsplit(r.url).netloc != server.authority else None)
                        page.goto(server.origin+"/#"+server.token)
                        expect(page.locator("#status")).to_have_text("Not collected.")
                        expect(page.locator("#reports")).to_be_empty()
                        assert "#" not in page.url
                        page.locator("#collect").click()
                        expect(page.locator("#status")).to_contain_text("Snapshot returned",timeout=120000)
                        expect(page.locator("#reports section")).to_have_count(3)
                        expect(page.locator("#reports")).to_contain_text(str(project))
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        page.locator("#clear").click()
                        expect(page.locator("#reports")).to_be_empty()
                        assert not remote, remote
                        page.close()
                    browser.close()
                print("PASS: real CLI bridge, request rejection, no remote requests, explicit collection and clear")
            finally:
                server.shutdown()
                thread.join()

if __name__=="__main__":
    main()
