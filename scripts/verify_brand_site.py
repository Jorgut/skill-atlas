#!/usr/bin/env python3
"""Browser acceptance for the published site/ tree. Run after playwright install."""
import argparse
import functools
import http.server
import io
import re
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1] / "site"
PAGES = ("", "zh-CN/", "ru/", "brand/", "zh-CN/brand/", "ru/brand/")
SIZES = ((390, 844), (768, 1024), (1280, 900))

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

def rendered_mark(image):
    # ViewBox-only SVGs need not report a nonzero naturalWidth in every engine.
    # Decode and inspect actual pixels so blank or broken images still fail.
    image.evaluate("(el) => el.decode()")
    expect(image).to_be_visible()
    shot = Image.open(io.BytesIO(image.screenshot(animations="allow"))).convert("RGB")
    light = sum(1 for r, g, b in shot.getdata() if min(r, g, b) >= 190)
    assert light > shot.width * shot.height * 0.012, ("SVG foreground missing", shot.size, light)
    return shot

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", choices=("chromium", "firefox", "webkit"), required=True)
    args = parser.parse_args()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/"
    count = 0
    try:
        with sync_playwright() as pw:
            browser = getattr(pw, args.browser).launch()
            for width, height in SIZES:
                context = browser.new_context(viewport={"width": width, "height": height}, reduced_motion="no-preference")
                for path in PAGES:
                    page = context.new_page()
                    errors, failed = [], []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.on("response", lambda response: failed.append(response.url) if response.url.startswith(base) and response.status >= 400 else None)
                    page.goto(base + path, wait_until="load")
                    notice = page.locator("footer .copyright-notice")
                    expect(notice).to_have_count(1)
                    expect(notice).to_contain_text("© 2026 Altankhuu JORGUTYN")
                    expect(notice.locator('a[href="https://github.com/Jorgut/skill-atlas/blob/main/LICENSE"]')).to_be_visible()
                    assert notice.evaluate("(el) => el.getBoundingClientRect().right <= innerWidth + 1"), (path, width, "footer")
                    panel = page.locator("[data-brand-preview]")
                    button = panel.locator("button")
                    image = panel.locator("img")
                    expect(button).to_be_visible()
                    expect(button).to_have_attribute("aria-pressed", "false")
                    rendered_mark(image)
                    still = image.get_attribute("src")
                    assert "evolution-animated.svg" not in still
                    assert panel.evaluate("(el) => el.getBoundingClientRect().right <= innerWidth + 1"), (path, width)
                    if "brand/" in path:
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (path, width)
                        links = page.locator("a[download]")
                        assert links.count() == 10, path
                        for href in links.evaluate_all("(els) => els.map(el => el.href)"):
                            response = context.request.get(href)
                            assert response.ok, href
                    else:
                        expect(page.locator('nav a[href="brand/"]')).to_have_count(1)
                    button.focus()
                    expect(button).to_be_focused()
                    button.press("Enter")
                    expect(button).to_have_attribute("aria-pressed", "true")
                    expect(image).to_have_attribute("src", re.compile(r"evolution-animated\.svg\?play="))
                    rendered_mark(image)
                    button.press("Enter")
                    expect(button).to_have_attribute("aria-pressed", "false")
                    expect(image).to_have_attribute("src", still)
                    button.click()
                    page.emulate_media(reduced_motion="reduce")
                    expect(button).to_be_disabled()
                    expect(button).to_have_attribute("aria-pressed", "false")
                    expect(image).to_have_attribute("src", still)
                    page.emulate_media(reduced_motion="no-preference")
                    expect(button).to_be_enabled()
                    assert not errors, (path, errors)
                    assert not failed, (path, failed)
                    count += 1
                    page.close()
                context.close()
            page = browser.new_page(reduced_motion="reduce")
            page.goto(base+"brand/", wait_until="load")
            expect(page.locator("[data-brand-preview] button")).to_be_disabled()
            page.emulate_media(reduced_motion="no-preference")
            button = page.locator("[data-brand-preview] button")
            button.click()
            expect(button).to_have_attribute("aria-pressed", "true")
            motion_image = page.locator("[data-brand-preview] img")
            first = rendered_mark(motion_image)
            page.wait_for_timeout(2200)
            second = rendered_mark(motion_image)
            assert ImageChops.difference(first, second).getbbox() is not None, "Animation did not change rendered pixels"
            expect(button).to_have_attribute("aria-pressed", "false", timeout=20000)
            expect(page.locator("[data-brand-preview] img")).to_have_attribute("src", "../assets/brand/atlas.svg")
            page.close()
            context = browser.new_context(java_script_enabled=False)
            page = context.new_page()
            page.goto(base+"brand/", wait_until="load")
            expect(page.locator("[data-brand-preview] button")).to_be_hidden()
            expect(page.locator("[data-brand-preview] img")).to_be_visible()
            assert page.locator("a[download]").count() == 10
            context.close()
            browser.close()
        print(f"{args.browser}: {count} locale/viewport checks plus auto-stop and no-JS passed")
    finally:
        server.shutdown()
        server.server_close()

if __name__ == "__main__":
    main()
