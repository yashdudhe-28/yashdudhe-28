# yashdudhe-28 · Neon District GitHub profile

Every section of your old README (links, achievements, tech stack, connect) redrawn as animated SVGs in a
cyberpunk "Neon District" theme (magenta and cyan neon, cut corners, scanlines, glitch titles), plus a 3D
contribution city and a koi tank. Pure Python 3.9+ (standard library only). No JavaScript, no web fonts, no
outside widgets, no external images at all.

## 1. Preview on your computer

```bash
python3 build.py --fetch      # real data from GitHub (needs internet)
python3 preview.py            # makes preview/index.html
python3 tools/check_compat.py # GitHub-compatibility check
```
Windows: double-click `run.bat`. macOS/Linux: `./run.sh`. Open `preview/index.html` and scroll slowly: the city
rises and the koi swims only when each image scrolls into view (browsers pause offscreen animations).

The ZIP ships with **SAMPLE data** (the city, streaks and stats are labelled sample) because the build
environment could not reach GitHub. `--fetch` replaces all of it with your real numbers.
For commits, pull requests and languages by code size, set a token first:
`GH_TOKEN=$(gh auth token) python3 build.py --fetch` (without one it still works from public data).

## 2. What is live and what is static

| section | source |
|---|---|
| Hero text, tagline, chips, contact tiles, connect buttons, tech stack, badge list | `profile.json` (copied from your old README) |
| Streaks, 3D city, koi tank, language donut | live GitHub data, refreshed daily |
| Achievements | the real GitHub badge images (saved in `assets/badges/`), as in your old README |
| Tech icons | the open-source Skill Icons set, saved in `assets/icons/` and embedded in the stack panel |

Notes:
- **Tagline:** "CODE. BUILD. SHIP." is a placeholder. Change `tagline` in `profile.json`.
- **Hero chips** (PYTHON, REACT, FLASK, C++) are picked from your stack. Edit `pills`.
- **Portfolio links:** your old README had two. The PORTFOLIO tile at the top uses the Netlify one and the
  Connect button uses the Vercel one, exactly as before. Change either in `profile.json`.
- Your old banner image (`bannery.png`) was not part of this project. The hero replaces it.
- The streak panel counts the last 12 months only (GitHub's public calendar), and says so.

## 3. Go live

1. Open (or create) the public repo named exactly `yashdudhe-28`.
2. Copy in: `README.md`, `assets/`, `data/`, `build.py`, `profile.json`, `.github/`, `tools/`, `preview.py`.
3. Settings -> Actions -> General -> Workflow permissions -> **Read and write**.
4. Actions -> *Update profile city and koi pond* -> Run workflow. It then runs every day at 00:30 UTC.

Optional: to count private work, add a classic PAT (`read:user`) as secret `PROFILE_TOKEN`.

## 4. Customize

Edit `profile.json` (texts, links, badges, stack), then `python3 build.py` and refresh the preview.
To add a tech icon, drop an SVG into `assets/icons/` and add `["Name", "FileNameWithoutSvg"]` to the stack.
