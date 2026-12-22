# Skill Atlas showcase site

Static, dependency-free, trilingual showcase site for Skill Atlas. GitHub Pages
serves this directory directly (`.github/workflows/pages.yml`); there is no build
step. The Signal Desk redesign uses one shared stylesheet and a text/terminal
hero: no stock photography and no remote assets.

Pages:

| Page | Path |
| --- | --- |
| English | `/` (`index.html`) |
| Simplified Chinese | `/zh-CN/` |
| Russian | `/ru/` |
| Trust Gate animation (lang param optional) | `/trust-gate/index.html` |

The visual language matches the current README hero: near-black canvas, brand
blue and lime signal accents, monospace labels, display type, a security-audit
transcript and numbered evidence cards. The README hero images are captured
from the three localized hero sections.

The homepage also embeds the 14.2 s Trust Gate animation in an iframe. Its frame
posts its content height to the parent (`trust-gate-embed.js`) so the iframe
fits at any viewport. `?lang=zh-CN` / `?lang=ru` localizes its static labels; the
command output stays as emitted by the tool. The animation is illustrative data
and includes its own controls. No trackers, cookies, analytics, external fonts or
third-party scripts are loaded.

## Preview locally

```bash
# from the repository root
python3 -m http.server 8000 --directory site
```

Then open:

- <http://127.0.0.1:8000/>
- <http://127.0.0.1:8000/zh-CN/>
- <http://127.0.0.1:8000/ru/>

## Screenshots

`scripts/screenshot.sh` captures all three pages with headless Chrome:

```bash
scripts/screenshot.sh
```

Use a local URL for offline capture:

```bash
scripts/screenshot.sh /tmp/skill-atlas-shots http://127.0.0.1:8000/
```

Wide captures are viewport screenshots; request a taller `WINDOW_SIZE` to see the
whole page in one image.

## Limits

- No trackers, cookies, analytics, third-party fonts or external assets; only
  links to the repository and documentation.
- The screenshot script needs network access for the default deployed URL;
  pass a local URL for offline captures.
- Screenshot PNGs are not committed to the repository.
