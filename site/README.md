# Skill Atlas showcase site

Static, dependency-free, trilingual showcase site for Skill Atlas. GitHub Pages
serves this directory directly (`.github/workflows/pages.yml`); there is no build
step. The redesign uses one shared stylesheet, a dark city-atlas hero and a
single local WebP asset.

Pages:

| Page | Path |
| --- | --- |
| English | `/` (`index.html`) |
| Simplified Chinese | `/zh-CN/` |
| Russian | `/ru/` |

The visual language matches the current README hero and profile: near-black
city-map canvas, teal signal accents, monospace labels, large display type, and
rounded evidence cards. No trackers, cookies, analytics, external fonts or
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
