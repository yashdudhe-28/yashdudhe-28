#!/usr/bin/env python3
"""
GitHub Profile Alive - generator for yashdudhe-28.

Pure Python standard library. Produces animated SVG panels (they animate inside
GitHub README <img> tags: SMIL + CSS only, no scripts, no external resources).

    python3 build.py            build from data/stats.json (or sample data if missing)
    python3 build.py --fetch    fetch REAL data from GitHub, then build
    python3 build.py --demo     force clearly-labelled SAMPLE data

Token: optional. In GitHub Actions GITHUB_TOKEN/GH_TOKEN is used (richer stats).
Locally with no token it still works using public endpoints.
"""
import colorsys
import datetime as dt
import html
import json
import math
import os
import random
import re
import sys
import textwrap
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
DATA = ROOT / "data" / "stats.json"

SANS = "'Space Grotesk','Inter','Segoe UI',system-ui,-apple-system,'Helvetica Neue',Arial,sans-serif"
MONO = "ui-monospace,'SFMono-Regular','JetBrains Mono',Menlo,Consolas,'Liberation Mono',monospace"

LANG_COLORS = {
    "Python": "#3572A5", "JavaScript": "#f1e05a", "TypeScript": "#3178c6", "HTML": "#e34c26",
    "CSS": "#7a5cc4", "Java": "#b07219", "C++": "#f34b7d", "C": "#8a8a8a", "C#": "#178600",
    "Jupyter Notebook": "#DA5B0B", "Shell": "#89e051", "Go": "#00ADD8", "Rust": "#dea584",
    "PHP": "#8892bf", "Kotlin": "#A97BFF", "Dart": "#00B4AB", "Ruby": "#CC342D",
    "Swift": "#F05138", "Vue": "#41b883", "SCSS": "#c6538c", "Dockerfile": "#384d54",
    "Other": "#5b6283",
}


def esc(s):
    return html.escape(str(s), quote=True)


def tpl(s, **kw):
    for k, v in kw.items():
        s = s.replace("@@" + k + "@@", str(v))
    return s


def hsl(h, s, l):
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360.0, l, s)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def fmt_date(d, with_day=True):
    return (f"{d.day} " if with_day else "") + d.strftime("%b %Y")


# ----------------------------------------------------------------------------
# DATA: fetch (real) or sample (clearly labelled)
# ----------------------------------------------------------------------------
def http_json(url, token=None, body=None):
    headers = {"User-Agent": "github-profile-alive", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def http_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "github-profile-alive"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def parse_contrib_html(page):
    """Parse github.com/users/<u>/contributions HTML into [(date,count)]."""
    tips = {}
    for m in re.finditer(r"<tool-tip\b[^>]*\bfor=\"([^\"]+)\"[^>]*>([^<]*)</tool-tip>", page):
        txt = m.group(2).strip()
        n = re.match(r"(\d[\d,]*)\s+contribution", txt)
        tips[m.group(1)] = int(n.group(1).replace(",", "")) if n else 0
    days = []
    for m in re.finditer(r"<td\b[^>]*>", page):
        tag = m.group(0)
        d = re.search(r"data-date=\"(\d{4}-\d\d-\d\d)\"", tag)
        if not d:
            continue
        i = re.search(r"\bid=\"([^\"]+)\"", tag)
        lvl = re.search(r"data-level=\"(\d)\"", tag)
        count = tips.get(i.group(1)) if i else None
        if count is None:
            count = 0 if (lvl and lvl.group(1) == "0") else (int(lvl.group(1)) if lvl else 0)
        days.append({"date": d.group(1), "count": count})
    days.sort(key=lambda x: x["date"])
    return days


def fetch_real(login, cfg):
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    print(f"[fetch] user={login} token={'yes' if token else 'no (public endpoints only)'}")
    user = http_json(f"https://api.github.com/users/{login}", token)

    repos, page = [], 1
    while True:
        chunk = http_json(
            f"https://api.github.com/users/{login}/repos?per_page=100&page={page}&sort=pushed", token)
        repos += chunk
        if len(chunk) < 100:
            break
        page += 1
    owned = [r for r in repos if not r.get("fork")]

    # contribution calendar
    commits = prs = None
    days = []
    if token:
        try:
            q = """query($login:String!){user(login:$login){contributionsCollection{
              totalCommitContributions totalPullRequestContributions
              contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}"""
            res = http_json("https://api.github.com/graphql", token, {"query": q, "variables": {"login": login}})
            cc = res["data"]["user"]["contributionsCollection"]
            commits, prs = cc["totalCommitContributions"], cc["totalPullRequestContributions"]
            for w in cc["contributionCalendar"]["weeks"]:
                for d in w["contributionDays"]:
                    days.append({"date": d["date"], "count": d["contributionCount"]})
        except Exception as e:  # noqa
            print("[fetch] graphql failed, falling back to HTML calendar:", e)
            days = []
    if not days:
        days = parse_contrib_html(http_text(f"https://github.com/users/{login}/contributions"))
    if not days:
        raise RuntimeError("could not read the contribution calendar")
    days.sort(key=lambda x: x["date"])

    # languages: by code size when a token is available, else by primary language per repo
    langs, by = {}, "repos"
    if token:
        try:
            for r in sorted(owned, key=lambda r: r.get("pushed_at") or "", reverse=True)[:50]:
                l = http_json(f"https://api.github.com/repos/{r['full_name']}/languages", token)
                for k, v in l.items():
                    langs[k] = langs.get(k, 0) + v
            by = "code size"
        except Exception as e:  # noqa
            print("[fetch] language API failed, using primary languages:", e)
            langs = {}
    if not langs:
        for r in owned:
            if r.get("language"):
                langs[r["language"]] = langs.get(r["language"], 0) + 1
        by = "repos"
    languages = [{"name": k, "weight": v} for k, v in sorted(langs.items(), key=lambda kv: -kv[1])]

    # featured candidates
    def pack(r):
        return {"name": r["name"], "full_name": r["full_name"], "description": r.get("description") or "",
                "language": r.get("language") or "", "stars": r.get("stargazers_count", 0),
                "forks": r.get("forks_count", 0), "url": r["html_url"], "pushed": r.get("pushed_at") or ""}

    excl = {x.lower() for x in cfg.get("exclude_repos", [])}
    cands = [pack(r) for r in owned if r["name"].lower() not in excl and not r.get("archived")]
    cands.sort(key=lambda r: (-r["stars"], r["pushed"]), reverse=False)
    cands.sort(key=lambda r: (r["stars"], r["pushed"]), reverse=True)
    featured = []
    for name in cfg.get("featured", []):
        try:
            full = name if "/" in name else f"{login}/{name}"
            featured.append(pack(http_json(f"https://api.github.com/repos/{full}", token)))
        except Exception as e:  # noqa
            print("[fetch] featured repo failed:", name, e)
    for c in cands:
        if len(featured) >= cfg.get("featured_count", 4):
            break
        if all(c["full_name"] != f["full_name"] for f in featured):
            featured.append(c)

    project_meta = {}
    for pr in cfg.get("projects", []):
        try:
            full = pr["repo"].split("github.com/")[-1].strip("/")
            r = http_json(f"https://api.github.com/repos/{full}", token)
            project_meta[pr["name"]] = {"language": r.get("language") or "", "stars": r.get("stargazers_count", 0),
                                        "forks": r.get("forks_count", 0)}
        except Exception as e:  # noqa
            print("[fetch] project meta failed:", pr.get("name"), e)

    return {
        "sample": False,
        "project_meta": project_meta,
        "updated": dt.date.today().isoformat(),
        "login": login,
        "followers": user.get("followers", 0),
        "public_repos": user.get("public_repos", len(repos)),
        "stars": sum(r.get("stargazers_count", 0) for r in owned),
        "forks": sum(r.get("forks_count", 0) for r in owned),
        "commits": commits, "prs": prs,
        "days": days,
        "languages": languages, "languages_by": by,
        "repos": featured,
    }


def sample_data(login):
    """Deterministic, clearly-labelled demo data so the design can be previewed offline."""
    rnd = random.Random(2026)
    end = dt.date.today()
    start = end - dt.timedelta(days=364)
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)  # back to Sunday
    days, d, wk = [], start, 0
    while d <= end:
        if d.weekday() == 6:
            wk += 1
        burst = max(0.0, math.sin(wk / 5.2) * 0.9 + math.sin(wk / 2.3) * 0.4)
        p = 0.18 + 0.55 * burst
        c = 0
        if rnd.random() < p:
            c = max(1, int(rnd.expovariate(1 / (2 + 9 * burst))))
        if rnd.random() < 0.012:
            c += rnd.randint(18, 34)
        days.append({"date": d.isoformat(), "count": c})
        d += dt.timedelta(days=1)
    langs = [("Python", 48.9), ("JavaScript", 16.0), ("TypeScript", 12.7), ("CSS", 11.4),
             ("Jupyter Notebook", 5.6), ("HTML", 3.0), ("Shell", 2.4)]
    return {
        "sample": True, "project_meta": {}, "updated": end.isoformat(), "login": login,
        "followers": 0, "public_repos": 0, "stars": 0, "forks": 0, "commits": None, "prs": None,
        "days": days,
        "languages": [{"name": n, "weight": w} for n, w in langs], "languages_by": "sample",
        "repos": [
            {"name": f"sample-project-{i}", "full_name": f"{login}/sample-project-{i}",
             "description": "Placeholder card. Your real repositories replace this after a fetch.",
             "language": l, "stars": 0, "forks": 0, "url": f"https://github.com/{login}", "pushed": ""}
            for i, l in enumerate(["Python", "TypeScript", "JavaScript", "HTML"], 1)
        ],
    }


# ----------------------------------------------------------------------------
# STATS
# ----------------------------------------------------------------------------
def grid_from_days(days):
    """Return (W, cells) with cells[(week, weekday_sun0)] = (date, count)."""
    ds = [(dt.date.fromisoformat(x["date"]), x["count"]) for x in days]
    ds.sort()
    first = ds[0][0]
    first_sun = first - dt.timedelta(days=(first.weekday() + 1) % 7)
    cells = {}
    for d, c in ds:
        w = (d - first_sun).days // 7
        cells[(w, (d.weekday() + 1) % 7)] = (d, c)
    W = max(k[0] for k in cells) + 1
    return W, cells


def streaks(days):
    best = cur = 0
    for x in days:
        if x["count"] > 0:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    # current streak (ignore an empty "today")
    run = 0
    seq = list(days)
    if seq and seq[-1]["count"] == 0:
        seq = seq[:-1]
    for x in reversed(seq):
        if x["count"] > 0:
            run += 1
        else:
            break
    return best, run


def levels(count, mx):
    if count <= 0:
        return 0
    q = mx / 4.0
    return 1 if count <= q else 2 if count <= 2 * q else 3 if count <= 3 * q else 4


# ----------------------------------------------------------------------------
# THEME: NEON DISTRICT  (cyberpunk night city: magenta + cyan neon, cut corners, scanlines)
# ----------------------------------------------------------------------------
import base64

SANS = "'Helvetica Neue',Helvetica,Arial,'Liberation Sans',system-ui,sans-serif"
MONO = "ui-monospace,'SFMono-Regular','JetBrains Mono',Menlo,Consolas,'DejaVu Sans Mono','Liberation Mono',monospace"
SERIF = MONO

BG = "#0a0614"
WARM = "#f2e9ff"
MUTE = "#a894d6"
DIM = "#6f5f99"
M = "#ff2a9d"        # magenta neon
C = "#00e5ff"        # cyan neon
Y = "#f5f06a"        # tag yellow
GOLD = M             # (name kept for the city/koi code) accent
GOLD2 = "#ffb3e0"
GOLD3 = "#8a1a8f"
ONGOLD = "#0a0418"
LN = C
YEL = Y
RAMP = ["#ff2a9d", "#d12aa8", "#9a2ab0", "#6a2290", "#4a1a6e", "#3a3050"]

REDUCED = "@media (prefers-reduced-motion: reduce){*{animation:none!important}}"
SCAN = '<pattern id="sl" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="1" fill="#fff" fill-opacity=".035"/></pattern>'


def svg_open(w, h, label, css=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{esc(label)}"><title>{esc(label)}</title><style>{css}{REDUCED}</style>')


def _hex(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in c)


def heat(v):
    v = max(0.0, min(1.0, v))
    if v < .5:
        a, b, t = (70, 20, 110), (240, 40, 170), v / .5
    else:
        a, b, t = (240, 40, 170), (255, 215, 245), (v - .5) / .5
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def shade(c, k):
    return _hex(tuple(v * k for v in c))


def dust(rnd, w, h, n, ymin=0.4, color=GOLD2):
    out = []
    for _ in range(n):
        x = rnd.randint(16, w - 16)
        y0 = rnd.randint(int(h * ymin), h)
        d = rnd.uniform(8, 17)
        b = rnd.uniform(0, 9)
        r = rnd.choice([0.7, 1.0, 1.4])
        out.append(
            f'<circle cx="{x}" cy="{y0}" r="{r}" fill="{color}" opacity="0">'
            f'<animate attributeName="cy" values="{y0};{y0 - rnd.randint(90, 190)}" dur="{d:.1f}s" begin="{b:.1f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;.8;0" dur="{d:.1f}s" begin="{b:.1f}s" repeatCount="indefinite"/></circle>')
    return "".join(out)


def stars_layer(rnd, w, h, n, y0=8):
    return "".join(
        f'<circle cx="{rnd.randint(12, w - 12)}" cy="{rnd.randint(y0, h - 10)}" r="{rnd.choice([0.7, 0.9, 1.1])}" '
        f'fill="{WARM}" opacity="0"><animate attributeName="opacity" values="0;.55;0" '
        f'dur="{rnd.uniform(2.5, 6):.1f}s" begin="{rnd.uniform(0, 5):.1f}s" repeatCount="indefinite"/></circle>'
        for _ in range(n))


def cut(W, H, c=18):
    """cut-corner outline (top-right and bottom-left)"""
    return f"M0,0 H{W - c} L{W},{c} V{H} H{c} L0,{H - c} Z"


def frame(W, H, r=2, op=".5", col=None, c=14):
    col = col or C
    return (f'<path d="{cut(W, H, c)}" fill="none" stroke="{col}" stroke-opacity=".22" stroke-width="5"/>'
            f'<path d="{cut(W, H, c)}" fill="none" stroke="{col}" stroke-opacity="{op}" stroke-width="1.4"/>')


def ticks(W, H, m=0, L=9, col=None, sw=2):
    return ""


def panel_bg(id_="pbg"):
    return (f'<linearGradient id="{id_}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1c0838"/>'
            f'<stop offset="1" stop-color="#0c0a26"/></linearGradient>{SCAN}')


def panel(W, H, c=14):
    return f'<path d="{cut(W, H, c)}" fill="url(#pbg)"/><path d="{cut(W, H, c)}" fill="url(#sl)"/>'


def sweep(id_, W, H, begin, dur="6.5s", w=80, op=".22"):
    d = (f'<linearGradient id="{id_}g" x1="0" x2="1"><stop offset="0" stop-color="{C}" stop-opacity="0"/>'
         f'<stop offset=".5" stop-color="#fff" stop-opacity="{op}"/><stop offset="1" stop-color="{M}" stop-opacity="0"/></linearGradient>')
    e = (f'<rect x="-{w + 30}" width="{w}" height="{H}" fill="url(#{id_}g)" transform="skewX(-20)">'
         f'<animate attributeName="x" values="-{w + 30};{W + 60};{W + 60}" keyTimes="0;.4;1" dur="{dur}" begin="{begin}s" repeatCount="indefinite"/></rect>')
    return d, e


def glitch(x, y, text, size, anchor="start", weight=900, ls=0, tl=None, delay=0.0):
    """white text with magenta/cyan offset copies that jitter briefly"""
    extra = f' textLength="{tl}" lengthAdjust="spacingAndGlyphs"' if tl else ""
    base = f'font-family="{SANS}" font-size="{size}" font-weight="{weight}" letter-spacing="{ls}" text-anchor="{anchor}"{extra}'
    jm = f'{x + 3};{x + 3};{x + 9};{x - 2};{x + 3};{x + 3}'
    jc = f'{x - 3};{x - 3};{x - 9};{x + 2};{x - 3};{x - 3}'
    kt = "0;.9;.92;.95;.97;1"
    return (f'<text x="{x - 3}" y="{y}" {base} fill="{C}"><animate attributeName="x" values="{jc}" keyTimes="{kt}" dur="5s" begin="{delay}s" repeatCount="indefinite"/>{esc(text)}</text>'
            f'<text x="{x + 3}" y="{y}" {base} fill="{M}"><animate attributeName="x" values="{jm}" keyTimes="{kt}" dur="5s" begin="{delay}s" repeatCount="indefinite"/>{esc(text)}</text>'
            f'<text x="{x}" y="{y}" {base} fill="#fff">{esc(text)}</text>')


# ----------------------------------------------------------------------------
# HERO
# ----------------------------------------------------------------------------
def svg_hero(P):
    W, H = 900, 400
    rnd = random.Random(21)
    first, _, last = P["name"].upper().partition(" ")
    # skyline
    towers = [(470, 70, 150), (550, 52, 225), (612, 92, 135), (714, 58, 270), (782, 84, 190), (876, 70, 120), (810, 60, 110)]
    tw = ""
    for i, (x, w, h) in enumerate(towers):
        tw += f'<rect x="{x}" y="{H - h}" width="{w}" height="{h}" fill="#090f2c" stroke="{C}" stroke-opacity=".4"/>'
        for r in range(1, h // 18):
            for k in range(1, max(2, w // 16)):
                if rnd.random() < .55:
                    wx, wy = x + 6 + (k - 1) * 14, H - h + r * 18 - 6
                    col = C if rnd.random() < .7 else M
                    if rnd.random() < .22:
                        tw += (f'<rect x="{wx}" y="{wy}" width="8" height="4" fill="{col}"><animate attributeName="opacity" values="1;1;.1;1;.1;1" '
                               f'keyTimes="0;.5;.55;.6;.65;1" dur="{rnd.uniform(3, 8):.1f}s" begin="{rnd.uniform(0, 4):.1f}s" repeatCount="indefinite"/></rect>')
                    else:
                        tw += f'<rect x="{wx}" y="{wy}" width="8" height="4" fill="{col}" opacity=".6"/>'
    # sun with scan-cut
    stripes = "".join(f'<rect x="660" y="{150 + i * 14}" width="200" height="{2 + i * 1.3:.1f}" fill="#000"/>' for i in range(0, 6))
    sun = (f'<mask id="sm"><rect x="660" y="30" width="200" height="200" fill="#fff"/>{stripes}</mask>'
           f'<linearGradient id="sg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ff2a9d"/><stop offset="1" stop-color="#ff9a3c"/></linearGradient>')
    rain = ""
    for _ in range(46):
        x = rnd.randint(0, W + 60)
        d = rnd.uniform(.9, 1.8)
        rain += (f'<line x1="{x}" y1="0" x2="{x - 7}" y2="24" stroke="{C}" stroke-opacity="{rnd.uniform(.12, .32):.2f}">'
                 f'<animateTransform attributeName="transform" type="translate" values="0 -40;-60 {H + 40}" dur="{d:.2f}s" begin="{rnd.uniform(0, 1.5):.2f}s" repeatCount="indefinite"/></line>')
    pills, px = "", 48
    for t in P["pills"]:
        pw = int(len(t) * 9.6 + 30)
        pills += (f'<rect x="{px}.5" y="316.5" width="{pw}" height="28" fill="none" stroke="{C}" stroke-width="1.4"/>'
                  f'<rect x="{px}.5" y="316.5" width="{pw}" height="28" fill="{C}" fill-opacity=".08"/>'
                  f'<text x="{px + pw / 2}" y="335" text-anchor="middle" font-family="{MONO}" font-size="12" font-weight="800" letter-spacing="2.5" fill="{C}">{esc(t)}</text>')
        px += pw + 12
    s = svg_open(W, H, f"{P['name']} - hero")
    s += f"""<defs>{SCAN}{sun}<linearGradient id="hb" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1c0638"/><stop offset="1" stop-color="#08142e"/></linearGradient>
<clipPath id="cc"><path d="{cut(W, H, 34)}"/></clipPath></defs>
<g clip-path="url(#cc)"><rect width="{W}" height="{H}" fill="url(#hb)"/>
<circle cx="760" cy="130" r="86" fill="{M}" opacity=".25"><animate attributeName="opacity" values=".18;.34;.18" dur="4s" repeatCount="indefinite"/></circle>
<circle cx="760" cy="130" r="78" fill="url(#sg)" mask="url(#sm)"/>
{tw}{rain}
<rect width="{W}" height="{H}" fill="url(#sl)"/></g>
<text x="48" y="62" font-family="{MONO}" font-size="12" font-weight="800" letter-spacing="5" fill="{C}">&gt; NEON DISTRICT // PLAYER ONLINE<animate attributeName="opacity" values="1;1;.4;1" keyTimes="0;.9;.95;1" dur="3s" repeatCount="indefinite"/></text>
{glitch(48, 150, first, 88, tl=len(first) * 58, delay=0)}
{glitch(48, 238, last, 88, tl=len(last) * 58, delay=.3)}
<text x="48" y="282" font-family="{MONO}" font-size="14" font-weight="800" letter-spacing="2.5" fill="{Y}">@{esc(P['username'])} // {esc(P['tagline'])}</text>
{pills}
<path d="{cut(W, H, 34)}" fill="none" stroke="{M}" stroke-opacity=".3" stroke-width="6"/>
<path d="{cut(W, H, 34)}" fill="none" stroke="{M}" stroke-width="1.6"/>
<path d="{cut(W - 14, H - 14, 28)}" transform="translate(7 7)" fill="none" stroke="{C}" stroke-opacity=".45"/>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# SECTION HEADING
# ----------------------------------------------------------------------------
def svg_section(P, title, tag):
    W, H = 900, 64
    tw = int(len(title) * 21 + 20)
    bx = 30 + tw + 12
    bw = int(len(tag) * 9.4 + 24)
    s = svg_open(W, H, title)
    s += f"""{glitch(30, 42, title.upper(), 28, ls=2)}
<rect x="{bx}.5" y="16.5" width="{bw}" height="26" fill="none" stroke="{Y}" stroke-width="1.4"/>
<text x="{bx + bw / 2}" y="34" text-anchor="middle" font-family="{MONO}" font-size="11" font-weight="800" letter-spacing="2.5" fill="{Y}">{esc(tag)}</text>
<path d="M{bx + bw + 18} 30H{W - 30}" stroke="{M}" stroke-opacity=".7" stroke-dasharray="6 5" fill="none"><animate attributeName="stroke-dashoffset" values="11;0" dur="1.1s" repeatCount="indefinite"/></path>
<path d="M{W - 30} 22V38" stroke="{C}" stroke-width="2"/>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# CONTACT TILE
# ----------------------------------------------------------------------------
def svg_tile(P, label, value, idx, w=216, h=78):
    d, e = sweep(f"t{idx}", w, h, begin=idx * 0.8, op=".16")
    vs = round(min(17, 176 / (0.62 * max(1, len(value)))), 1)
    s = svg_open(w, h, f"{label}: {value}")
    s += f"""<defs>{panel_bg()}<clipPath id="c"><path d="{cut(w, h, 12)}"/></clipPath>{d}</defs>
<g clip-path="url(#c)">{panel(w, h, 12)}{e}</g>
<text x="16" y="28" font-family="{MONO}" font-size="10.5" font-weight="800" letter-spacing="3" fill="{M}">{esc(label)}</text>
<text x="16" y="{h - 20}" font-family="{MONO}" font-size="{vs}" font-weight="800" fill="{WARM}">{esc(value)}</text>
<text x="{w - 34}" y="28" font-family="{MONO}" font-size="14" font-weight="800" fill="{C}">&#8594;<animate attributeName="x" values="{w - 34};{w - 28};{w - 34}" dur="1.6s" repeatCount="indefinite"/></text>
{frame(w, h, c=12)}
</svg>"""
    return s


# ----------------------------------------------------------------------------
# ACHIEVEMENTS
# ----------------------------------------------------------------------------
def badge_file(name, tier):
    return name.lower().replace(" ", "-") + "-" + tier + ".png"


def svg_ach_rule(P):
    W, H = 900, 22
    s = svg_open(W, H, "")
    s += f"""<path d="M30 11H870" stroke="{C}" stroke-opacity=".7" stroke-dasharray="6 5" fill="none"><animate attributeName="stroke-dashoffset" values="11;0" dur="1.3s" repeatCount="indefinite"/></path>
<path d="M30 3V19M870 3V19" stroke="{M}" stroke-width="2"/></svg>"""
    return s


def svg_ach_caption(P):
    W, H = 900, 46
    n = len(P["achievements"])
    s = svg_open(W, H, f"{n} GitHub achievements unlocked")
    s += f"""<path d="M30 9H870" stroke="{C}" stroke-opacity=".7" stroke-dasharray="6 5" fill="none"/><path d="M30 1V17M870 1V17" stroke="{M}" stroke-width="2"/>
<text x="450" y="34" text-anchor="middle" font-family="{MONO}" font-size="11" font-weight="800" letter-spacing="3" fill="{MUTE}">{n} UNLOCKED  //  HOVER A BADGE FOR ITS NAME AND TIER</text></svg>"""
    return s


# ----------------------------------------------------------------------------
# TECH STACK  (real icons embedded, glowing tiles)
# ----------------------------------------------------------------------------
def _icon_uri(fname):
    raw = (ROOT / "assets" / "icons" / f"{fname}.svg").read_bytes()
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode()


def svg_stack(P):
    W = 900
    groups = P["stack"]
    PAD, STEP, T = 34, 92, 56
    H = 22
    body = ""
    k = 0
    for gi, (label, items) in enumerate(groups):
        y0 = H
        col = C if gi % 2 == 0 else M
        body += (f'<text x="{PAD}" y="{y0 + 18}" font-family="{MONO}" font-size="11.5" font-weight="800" letter-spacing="4" fill="{col}">{esc(label.upper())}</text>'
                 f'<path d="M{PAD + len(label) * 11 + 28} {y0 + 14}H{W - PAD}" stroke="{col}" stroke-opacity=".35" stroke-dasharray="4 5"/>')
        for j, (name, fn) in enumerate(items):
            x = PAD + j * STEP
            y = y0 + 32
            fl = 1.5 + (k % 4) * .5
            body += (f'<g><animateTransform attributeName="transform" type="translate" values="0 0;0 -3;0 0" dur="{3 + (k % 5) * .6:.1f}s" begin="{(k % 6) * .4:.1f}s" repeatCount="indefinite"/>'
                     f'<rect x="{x - 4}" y="{y - 4}" width="{T + 8}" height="{T + 8}" rx="16" fill="{col}" opacity=".16"><animate attributeName="opacity" values=".08;.26;.08" dur="{2.6 + (k % 4) * .5:.1f}s" repeatCount="indefinite"/></rect>'
                     f'<image href="{_icon_uri(fn)}" x="{x}" y="{y}" width="{T}" height="{T}"/></g>'
                     f'<text x="{x + T / 2}" y="{y + T + 22}" text-anchor="middle" font-family="{MONO}" font-size="10.5" fill="{MUTE}">{esc(name)}</text>')
            k += 1
        H = y0 + 32 + T + 36
    H += 10
    s = svg_open(W, H, "Tech stack: " + ", ".join(n for _, g in groups for n, _ in g))
    s += f"""<defs>{panel_bg()}<clipPath id="c"><path d="{cut(W, H, 20)}"/></clipPath></defs>
<g clip-path="url(#c)">{panel(W, H, 20)}{body}</g>
{frame(W, H, c=20, col=M)}
</svg>"""
    return s


# ----------------------------------------------------------------------------
# STREAK PANEL
# ----------------------------------------------------------------------------
def svg_streak(P, D):
    W, H = 900, 124
    days = D["days"]
    total = sum(x["count"] for x in days)
    best, cur = streaks(days)
    cols = [("TOTAL CONTRIBUTIONS", f"{total:,}", "last 12 months"), ("CURRENT STREAK", f"{cur}", "days"), ("LONGEST STREAK", f"{best}", "days, last 12 months")]
    s = svg_open(W, H + 10, "Contribution streak stats")
    s += f'<defs>{panel_bg()}<clipPath id="c"><path d="{cut(W, H, 20)}"/></clipPath></defs><g clip-path="url(#c)">{panel(W, H, 20)}'
    for i, (lab, val, sub) in enumerate(cols):
        cx = 150 + i * 300
        if i:
            s += f'<path d="M{i * 300} 18V{H - 18}" stroke="{M}" stroke-opacity=".5" stroke-dasharray="4 4"/>'
        s += (f'<g opacity="0"><animate attributeName="opacity" values="0;1" dur=".8s" begin="{.2 + i * .25:.2f}s" fill="freeze"/>'
              f'<text x="{cx}" y="34" text-anchor="middle" font-family="{MONO}" font-size="10.5" font-weight="800" letter-spacing="3" fill="{MUTE}">{lab}</text>'
              f'<text x="{cx}" y="82" text-anchor="middle" font-family="{SANS}" font-size="46" font-weight="900" fill="{C}">{val}</text>'
              f'<text x="{cx}" y="106" text-anchor="middle" font-family="{MONO}" font-size="10.5" fill="{GOLD2}">{sub}</text></g>')
    s += f"</g>{frame(W, H, c=20, col=C)}</svg>"
    return s


# ----------------------------------------------------------------------------
# 3D CITY (blueprint)
# ----------------------------------------------------------------------------
def svg_city(P, D):
    A = GOLD
    W, H = 900, 520
    wk, cells = grid_from_days(D["days"])
    days = D["days"]
    total = sum(x["count"] for x in days)
    active = sum(1 for x in days if x["count"] > 0)
    mx = max((c for _, c in cells.values()), default=1) or 1
    best_streak, cur_streak = streaks(days)

    tw, th = 9.6, 4.8
    X0, Y0 = 40 + 6 * tw, 205
    f = 0.86
    a, b = tw * f, th * f
    HMAX = 92.0

    best = max(cells.items(), key=lambda kv: kv[1][1])
    (bw, bd), (bdate, bcount) = best

    order = sorted(cells.items(), key=lambda kv: (kv[0][0] + kv[0][1], kv[0][0]))
    flat, bld = [], []
    best_top = None
    pt = lambda *ps: " ".join(f"{px:.1f},{py:.1f}" for px, py in ps)
    for (w, d), (date, c) in order:
        x = X0 + (w - d) * tw
        y = Y0 + (w + d) * th
        yc = y + th
        if c <= 0:
            flat.append(f'<polygon points="{x:.1f},{yc - b:.1f} {x + a:.1f},{yc:.1f} {x:.1f},{yc + b:.1f} {x - a:.1f},{yc:.1f}" fill="#1a0d33" stroke="#3a1a66" stroke-width=".6"/>')
            continue
        t = math.sqrt(c / mx)
        h = 7 + t * (HMAX - 7)
        rec = w / max(1, wk - 1)
        col = heat(0.22 + 0.55 * t + 0.23 * rec)
        top, left, right = _hex(col), shade(col, .34), shade(col, .18)
        T = (x, yc - b - h); R = (x + a, yc - h); B = (x, yc + b - h); L = (x - a, yc - h)
        R0 = (x + a, yc); B0 = (x, yc + b); L0 = (x - a, yc)
        delay = 0.15 + w * 0.032 + d * 0.012
        wave = 3.2 + w * 0.066
        bld.append(
            f'<g class="b" style="transform-origin:{x:.1f}px {yc:.1f}px;animation-delay:{delay:.2f}s">'
            f'<polygon points="{pt(L, B, B0, L0)}" fill="{left}"/>'
            f'<polygon points="{pt(B, R, R0, B0)}" fill="{right}"/>'
            f'<polygon points="{pt(T, R, B, L)}" fill="{top}" stroke="#fff" stroke-opacity=".18" stroke-width=".5"/>'
            f'<polygon class="w" points="{pt(T, R, B, L)}" style="animation-delay:{wave:.2f}s"/></g>')
        if (w, d) == (bw, bd):
            best_top = (x, yc - h)

    call = ""
    if best_top:
        bx, by = best_top
        bxl = min(max(bx + 26, 24), 440)
        byl = max(122, by - 70)
        call = (f'<line x1="{bx:.1f}" y1="{by:.1f}" x2="{bxl:.1f}" y2="{byl + 22:.1f}" stroke="{A}" stroke-opacity=".8" stroke-dasharray="2 3"/>'
                f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="4" fill="#fff"><animate attributeName="r" values="3;6;3" dur="1.8s" repeatCount="indefinite"/></circle>'
                f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="12" fill="none" stroke="{A}"><animate attributeName="r" values="4;16;4" dur="1.8s" repeatCount="indefinite"/><animate attributeName="opacity" values=".9;0;.9" dur="1.8s" repeatCount="indefinite"/></circle>'
                f'<rect x="{bxl:.1f}" y="{byl:.1f}" width="170" height="44" rx="5" fill="#0a0418" fill-opacity=".92" stroke="{A}" stroke-opacity=".8"/>'
                f'<text x="{bxl + 12:.1f}" y="{byl + 18:.1f}" font-family="{MONO}" font-size="10" letter-spacing="1.5" fill="{A}">BEST DAY · {esc(fmt_date(bdate).upper())}</text>'
                f'<text x="{bxl + 12:.1f}" y="{byl + 36:.1f}" font-family="{SERIF}" font-size="15" fill="{WARM}">{bcount} contributions</text>')

    tiles = []
    tiles.append(("commits", D["commits"], "12 months") if D.get("commits") is not None else ("followers", D["followers"], "on github"))
    tiles.append(("pull requests", D["prs"], "12 months") if D.get("prs") is not None else ("active days", active, "of the last year"))
    tiles += [("stars earned", D["stars"], "all repos"), ("forks", D["forks"], "all repos"),
              ("public repos", D["public_repos"], "owned"), ("best streak", best_streak, "days in a row")]
    tx, ty = 628, 64
    tl = ""
    for i, (lab, val, sub) in enumerate(tiles):
        cx = tx + (i % 2) * 132
        cy = ty + (i // 2) * 70
        tl += (f'<g opacity="0"><animate attributeName="opacity" values="0;1" dur=".6s" begin="{0.6 + i * 0.12:.2f}s" fill="freeze"/>'
               f'<rect x="{cx}" y="{cy}" width="124" height="62" rx="5" fill="#fff" fill-opacity=".035" stroke="{GOLD}" stroke-opacity=".22"/>'
               f'<rect x="{cx}" y="{cy + 12}" width="2.5" height="14" fill="{A}"/>'
               f'<text x="{cx + 12}" y="{cy + 20}" font-family="{MONO}" font-size="9.5" letter-spacing="1.5" fill="{MUTE}">{esc(lab.upper())}</text>'
               f'<text x="{cx + 12}" y="{cy + 44}" font-family="{SANS}" font-size="25" font-weight="800" fill="{WARM}">{esc(f"{val:,}")}</text>'
               f'<text x="{cx + 12}" y="{cy + 56}" font-family="{MONO}" font-size="8.5" letter-spacing="1" fill="{DIM}">{esc(sub.upper())}</text></g>')

    langs = D["languages"][:5]
    rest = sum(l["weight"] for l in D["languages"][5:])
    tot = sum(l["weight"] for l in D["languages"]) or 1
    segs = [(l["name"], l["weight"]) for l in langs] + ([("Other", rest)] if rest else [])
    cx0, cy0, r, sw = 668, 392, 36, 14
    C = 2 * math.pi * r
    cum = 0.0
    ring, leg = "", ""
    for i, (nme, wgt) in enumerate(segs):
        frac = wgt / tot
        ln = max(0.0, frac * C - 1.4)
        col = RAMP[min(i, len(RAMP) - 1)]
        ring += (f'<circle cx="{cx0}" cy="{cy0}" r="{r}" fill="none" stroke="{col}" stroke-width="{sw}" '
                 f'stroke-dasharray="0 {C:.2f}" stroke-dashoffset="{-cum:.2f}" transform="rotate(-90 {cx0} {cy0})">'
                 f'<animate attributeName="stroke-dasharray" from="0 {C:.2f}" to="{ln:.2f} {C - ln:.2f}" dur="1.1s" begin="{0.9 + i * 0.15:.2f}s" fill="freeze"/></circle>')
        cum += frac * C
        ly = 362 + i * 17
        leg += (f'<rect x="722" y="{ly - 8}" width="8" height="8" rx="2" fill="{col}"/>'
                f'<text x="737" y="{ly}" font-family="{SANS}" font-size="11.5" fill="{WARM}">{esc(nme)}</text>'
                f'<text x="878" y="{ly}" text-anchor="end" font-family="{MONO}" font-size="10.5" fill="{MUTE}">{frac * 100:.1f}%</text>')
    nlang = len(D["languages"])

    rnd = random.Random(11)
    sky = stars_layer(rnd, W, H, 36, 6) + dust(rnd, W, H, 18, .55)
    foot = ("SAMPLE DATA · RUN  python3 build.py --fetch  FOR REAL NUMBERS" if D["sample"] else
            f"ONE BUILDING PER DAY · TALLER = MORE CONTRIBUTIONS · UPDATED {fmt_date(dt.date.fromisoformat(D['updated'])).upper()}")
    footcol = A if D["sample"] else DIM

    css = (".b{animation:rise 1.1s cubic-bezier(.2,.85,.25,1) both}"
           "@keyframes rise{from{transform:scaleY(0)}to{transform:scaleY(1)}}"
           ".w{fill:#ffd3f0;opacity:0;animation:wave 9s linear infinite}"
           "@keyframes wave{0%{opacity:0}3.5%{opacity:.7}9%{opacity:0}100%{opacity:0}}"
           ".sh{animation:shoot 11s linear infinite;opacity:0}"
           "@keyframes shoot{0%{transform:translate(0,0);opacity:0}4%{opacity:1}14%{transform:translate(270px,96px);opacity:0}100%{transform:translate(270px,96px);opacity:0}}")
    s = svg_open(W, H + 12, "3D contribution city", css=css)
    s += f"""<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#07030f"/><stop offset=".65" stop-color="#12062a"/><stop offset="1" stop-color="#2a0a4a"/></linearGradient>
<radialGradient id="glow" cx=".42" cy=".78" r=".6"><stop offset="0" stop-color="{A}" stop-opacity=".2"/><stop offset="1" stop-color="{A}" stop-opacity="0"/></radialGradient>
<linearGradient id="trail" x1="0" x2="1"><stop offset="0" stop-color="{A}" stop-opacity="0"/><stop offset="1" stop-color="#fff"/></linearGradient>
<clipPath id="c"><rect width="{W}" height="{H}" rx="2"/></clipPath></defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="url(#bg)"/><rect width="{W}" height="{H}" fill="url(#glow)"/>{sky}
<line class="sh" x1="330" y1="40" x2="390" y2="58" stroke="url(#trail)" stroke-width="2" stroke-linecap="round"/></g>
<text x="32" y="38" font-family="{MONO}" font-size="12" letter-spacing="3" fill="{A}">// YEAR IN CODE</text>
<text x="32" y="86" font-family="{SERIF}" font-size="54" fill="{WARM}">{total:,}</text>
<text x="32" y="106" font-family="{MONO}" font-size="10.5" letter-spacing="1.5" fill="{MUTE}">CONTRIBUTIONS · LAST 12 MONTHS · {active} ACTIVE DAYS</text>
<g>{''.join(flat)}</g>
<g>{''.join(bld)}</g>
{call}
{tl}
<text x="628" y="334" font-family="{SERIF}" font-size="17" fill="{WARM}">Languages</text>
<text x="878" y="334" text-anchor="end" font-family="{MONO}" font-size="9.5" letter-spacing="1" fill="{DIM}">BY {esc(str(D.get('languages_by', 'repos')).upper())}</text>
<circle cx="{cx0}" cy="{cy0}" r="{r}" fill="none" stroke="#fff" stroke-opacity=".05" stroke-width="{sw}"/>
{ring}
<text x="{cx0}" y="{cy0 + 3}" text-anchor="middle" font-family="{SERIF}" font-size="21" fill="{WARM}">{nlang}</text>
<text x="{cx0}" y="{cy0 + 15}" text-anchor="middle" font-family="{MONO}" font-size="7.5" letter-spacing="1" fill="{MUTE}">LANGS</text>
{leg}
<text x="32" y="{H - 20}" font-family="{MONO}" font-size="10" letter-spacing="1.2" fill="{footcol}">{esc(foot)}</text>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="2" fill="none" stroke="{LN}" stroke-opacity=".5" stroke-width="1.4"/>{ticks(W, H, 0, 10)}
</svg>"""
    return s


# ----------------------------------------------------------------------------
# KOI POND (blueprint)
# ----------------------------------------------------------------------------
def plan_fish(empty, cols, rows):
    dirs = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]

    def nb(u):
        for dx, dy in dirs:
            v = (u[0] + dx, u[1] + dy)
            if v in empty:
                yield v

    if not empty:
        return [], {}
    start = min(empty, key=lambda p: (p[0], p[1]))
    path, eaten, eat_idx = [start], {start}, {start: 0}
    cur = start
    while True:
        prev, dq, target = {cur: None}, deque([cur]), None
        while dq:
            u = dq.popleft()
            if u != cur and u not in eaten:
                target = u
                break
            for v in nb(u):
                if v not in prev:
                    prev[v] = u
                    dq.append(v)
        if target is None:
            break
        seg, u = [], target
        while u != cur:
            seg.append(u)
            u = prev[u]
        seg.reverse()
        for u in seg:
            path.append(u)
            if u not in eaten:
                eaten.add(u)
                eat_idx[u] = len(path) - 1
        cur = target
    prev, dq = {cur: None}, deque([cur])
    while dq:
        u = dq.popleft()
        if u == start:
            break
        for v in nb(u):
            if v not in prev:
                prev[v] = u
                dq.append(v)
    if start in prev and cur != start:
        seg, u = [], start
        while u != cur:
            seg.append(u)
            u = prev[u]
        path += list(reversed(seg))
    return path, eat_idx


def svg_fish(P, D):
    A = GOLD
    W, H = 900, 250
    wk, cells = grid_from_days(D["days"])
    days = D["days"]
    total = sum(x["count"] for x in days)
    active = sum(1 for x in days if x["count"] > 0)
    mx = max((c for _, c in cells.values()), default=1) or 1
    pitch = 15.9
    gx, gy = (W - wk * pitch) / 2 + 1, 62
    cs = 12.6
    empty = {(w, d) for (w, d), (_, c) in cells.items() if c <= 0}
    path, eat_idx = plan_fish(empty, wk, 7)
    dt_step = 0.17
    T = max(10.0, (len(path) + 4) * dt_step)

    lvlcol = {1: "#3a1166", 2: "#8a1a8f", 3: "#d12aa8", 4: "#ff5fd0"}
    grid, food = [], []
    for (w, d), (_, c) in sorted(cells.items()):
        x, y = gx + w * pitch, gy + d * pitch
        if c > 0:
            grid.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cs}" height="{cs}" rx="3" fill="{lvlcol[levels(c, mx)]}"/>')
        else:
            grid.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cs}" height="{cs}" rx="3" fill="#150a24"/>')
            cx, cy = x + cs / 2, y + cs / 2
            if (w, d) in eat_idx:
                te = eat_idx[(w, d)] * dt_step
                a_ = te / T
                e_ = 0.25 / T
                b_ = min(max(a_ + 2 * e_, (T - 1.3) / T), 0.995)
                food.append(
                    f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="1.9" fill="{WARM}" opacity=".7">'
                    f'<animate attributeName="opacity" dur="{T:.2f}s" repeatCount="indefinite" '
                    f'keyTimes="0;{a_:.4f};{a_ + e_:.4f};{b_:.4f};1" values=".7;.7;0;0;.7"/></circle>')
            else:
                food.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="1.9" fill="{WARM}" opacity=".7"/>')

    pts = [(gx + w * pitch + cs / 2, gy + d * pitch + cs / 2) for (w, d) in path]
    vals = ";".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    flips, kts, last = [], [], 1
    n = len(pts)
    for i in range(1, n):
        dx = pts[i][0] - pts[i - 1][0]
        if abs(dx) > 0.1:
            s_ = 1 if dx > 0 else -1
            if s_ != last or not flips:
                flips.append(s_)
                kts.append((i - 1) / max(1, n - 1))
                last = s_
    if not flips or kts[0] > 0:
        flips.insert(0, 1)
        kts.insert(0, 0.0)
    flip_vals = ";".join(f"{v} 1" for v in flips)
    flip_kt = ";".join(f"{k:.5f}" for k in kts)

    OR = "#e0892b"
    fish = ""
    if pts:
        fish = f"""<g><animateTransform attributeName="transform" type="translate" dur="{T:.2f}s" repeatCount="indefinite" calcMode="linear" values="{vals}"/>
<g><animateTransform attributeName="transform" type="scale" dur="{T:.2f}s" repeatCount="indefinite" calcMode="discrete" keyTimes="{flip_kt}" values="{flip_vals}"/>
<g><animateTransform attributeName="transform" additive="sum" type="translate" values="0 0;0 -1.6;0 0" dur=".7s" repeatCount="indefinite"/>
<path d="M-9,0 L-23,-10 Q-18,0 -23,10 Z" fill="#ff9d3a"><animateTransform attributeName="transform" type="rotate" values="-14 -9 0;14 -9 0;-14 -9 0" dur=".45s" repeatCount="indefinite"/></path>
<ellipse cx="0" cy="0" rx="15" ry="9.5" fill="{WARM}"/>
<ellipse cx="-3" cy="-3" rx="6.5" ry="4" fill="{OR}"/><ellipse cx="6" cy="3.2" rx="3.6" ry="2.5" fill="{OR}"/>
<path d="M-4,-8.5 Q2,-18 9,-7.5 Z" fill="{OR}"/><path d="M0,4 Q-4,11 3,10 Z" fill="#ffd84a"/>
<circle cx="10" cy="-2.2" r="1.9" fill="#0a0a0a"/></g></g></g>"""

    rays = "".join(
        f'<polygon points="{x},0 {x + 70},0 {x + 20},{H} {x - 90},{H}" fill="{A}" opacity=".03"><animate attributeName="opacity" values=".015;.06;.015" dur="{6 + i}s" repeatCount="indefinite"/></polygon>'
        for i, x in enumerate((140, 400, 650)))
    rnd = random.Random(5)
    bubbles = ""
    for _ in range(11):
        bx = rnd.randint(30, W - 30)
        bubbles += (f'<circle cx="{bx}" cy="{H}" r="{rnd.uniform(1.6, 3.6):.1f}" fill="none" stroke="{GOLD2}" stroke-opacity=".4">'
                    f'<animate attributeName="cy" values="{H + 6};{rnd.randint(30, 60)}" dur="{rnd.uniform(9, 17):.1f}s" begin="{rnd.uniform(0, 9):.1f}s" repeatCount="indefinite"/>'
                    f'<animate attributeName="cx" values="{bx};{bx + 14};{bx - 8};{bx}" dur="{rnd.uniform(9, 17):.1f}s" repeatCount="indefinite"/></circle>')

    empty_n = len(empty)
    foot = (f"SAMPLE DATA · {active} ACTIVE DAYS · {total:,} CONTRIBUTIONS · {empty_n} EMPTY DAYS OF FOOD" if D["sample"] else
            f"{active} ACTIVE DAYS · {total:,} CONTRIBUTIONS · {empty_n} EMPTY DAYS OF FOOD")
    s = svg_open(W, H, "Contribution koi pond")
    s += f"""<defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#240a44"/><stop offset="1" stop-color="#07030f"/></linearGradient>
<clipPath id="c"><rect width="{W}" height="{H}" rx="2"/></clipPath></defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="url(#bg)"/>{rays}{bubbles}</g>
<text x="32" y="38" font-family="{MONO}" font-size="12" letter-spacing="3" fill="{A}">// KOI TANK</text>
<text x="{W - 32}" y="38" text-anchor="end" font-family="{MONO}" font-size="10.5" letter-spacing="1.5" fill="{MUTE}">THE KOI ONLY EATS EMPTY DAYS. THE COMMITS STAY.</text>
{''.join(grid)}
{''.join(food)}
{fish}
<text x="32" y="{H - 24}" font-family="{MONO}" font-size="10.5" letter-spacing="1.2" fill="{A if D['sample'] else MUTE}">{esc(foot)}</text>
<text x="{W - 32}" y="{H - 24}" text-anchor="end" font-family="{MONO}" font-size="10.5" letter-spacing="1.5" fill="{DIM}">REFILLED DAILY</text>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="2" fill="none" stroke="{LN}" stroke-opacity=".5" stroke-width="1.4"/>{ticks(W, H, 0, 10)}
</svg>"""
    return s




# ----------------------------------------------------------------------------
# CONNECT BUTTONS + FOOTER
# ----------------------------------------------------------------------------
def svg_wide_button(P, label, idx, w=216, h=54, solid=False, sub=None):
    col = M if idx % 2 else C
    txt = "#fff" if idx % 2 else "#041018"
    d, e = sweep(f"b{idx}", w, h, begin=idx * 0.7, dur="6s", op=".3")
    pts = f"14,0 {w},0 {w - 14},{h} 0,{h}"
    s = svg_open(w, h, label)
    s += f"""<defs><clipPath id="c"><polygon points="{pts}"/></clipPath>{d}</defs>
<polygon points="{pts}" fill="{col}" opacity=".28"/><g clip-path="url(#c)"><polygon points="{pts}" fill="{col}"/>{e}</g>
<text x="{w / 2}" y="{h / 2 + 5}" text-anchor="middle" font-family="{SANS}" font-size="15" font-weight="900" letter-spacing="4" fill="{txt}">{esc(label.upper())}</text>
</svg>"""
    return s


def svg_footer(P):
    W, H = 900, 110
    lines = "".join(f'<line x1="{450 + (x - 450) * .12:.1f}" y1="38" x2="{x}" y2="{H}" stroke="{M}" stroke-opacity=".55"/>' for x in range(-300, 1200, 75))
    hz = "".join(f'<line x1="0" y1="{y:.1f}" x2="{W}" y2="{y:.1f}" stroke="{C}" stroke-opacity=".45"/>' for y in (44, 54, 68, 88))
    s = svg_open(W, H, "Footer")
    s += f"""<defs><linearGradient id="fg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{M}" stop-opacity=".35"/><stop offset="1" stop-color="{M}" stop-opacity="0"/></linearGradient>
<clipPath id="c"><rect width="{W}" height="{H}"/></clipPath></defs>
<g clip-path="url(#c)"><rect y="38" width="{W}" height="{H - 38}" fill="url(#fg)"/>{lines}{hz}
<line x1="0" y1="38" x2="{W}" y2="38" stroke="{C}" stroke-width="2"/>
<rect y="38" width="140" height="{H - 38}" fill="{C}" opacity="0"><animate attributeName="x" values="-140;{W}" dur="5s" repeatCount="indefinite"/><animate attributeName="opacity" values="0;.12;0" dur="5s" repeatCount="indefinite"/></rect></g>
<text x="450" y="24" text-anchor="middle" font-family="{MONO}" font-size="11" font-weight="800" letter-spacing="3" fill="{MUTE}">{esc(P['name'].upper())}  //  HANDCRAFTED SVG  //  REFRESHED DAILY</text>
</svg>"""
    return s


# ----------------------------------------------------------------------------
# README
# ----------------------------------------------------------------------------
def readme(P, D):
    def img(name, alt, w="100%"):
        return f'<img src="assets/{name}" alt="{esc(alt)}" width="{w}"/>'

    def link(url, inner):
        return f'<a href="{esc(url)}">{inner}</a>'

    contacts = "\n".join("  " + link(c["url"], img(f"contact-{i + 1}.svg", f"{c['label']}: {c['value']}", "24%")) for i, c in enumerate(P["contacts"]))
    conn = "\n".join("  " + link(c["url"], img(f"connect-{i + 1}.svg", c["label"], "24%")) for i, c in enumerate(P["connect"]))
    badges = "\n".join(
        f'  <img src="assets/badges/{badge_file(n, t)}" alt="{esc(n)} ({t})" title="{esc(n)} - {t.capitalize()}" width="17%"/>'
        for n, t in P["achievements"])
    sec = lambda name, alt: f'<div align="center">\n  {img(name, alt)}\n</div>\n'
    return f"""<div align="center">
  {img('hero.svg', P['name'] + ' (@' + P['username'] + ')')}
</div>

<div align="center">
{contacts}
</div>

{sec('section-achievements.svg', 'GitHub Achievements')}
<div align="center">
  {img('ach-top.svg', '')}
</div>
<div align="center">
{badges}
</div>
<div align="center">
  {img('ach-bottom.svg', str(len(P['achievements'])) + ' GitHub achievements unlocked')}
</div>

{sec('section-stack.svg', 'Tech Stack')}
<div align="center">
  {img('stack.svg', 'Tech stack: ' + ', '.join(n for _, g in P['stack'] for n, _ in g))}
</div>

{sec('section-highlights.svg', 'GitHub Highlights')}
<div align="center">
  {img('streak.svg', 'Contribution totals and streaks')}
  {img('city.svg', '3D city of my GitHub contributions over the last 12 months, with stats and top languages')}
  {img('fish.svg', 'Koi tank: the koi only eats the empty days of my contribution graph')}
</div>

{sec('section-connect.svg', 'Connect with Me')}
<div align="center">
{conn}
</div>

<div align="center">
  {img('footer.svg', 'Footer')}
</div>
"""


# ----------------------------------------------------------------------------
# MAIN
# ----------------------------------------------------------------------------
def main():
    argv = sys.argv[1:]
    P = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
    login = P["username"]

    if "--fetch" in argv:
        D = fetch_real(login, P)
        DATA.parent.mkdir(exist_ok=True)
        DATA.write_text(json.dumps(D, indent=1), encoding="utf-8")
        print(f"[fetch] saved {DATA.relative_to(ROOT)}")
    elif "--demo" in argv or not DATA.exists():
        D = sample_data(login)
        print("[build] using SAMPLE data (run with --fetch for real data)")
    else:
        D = json.loads(DATA.read_text(encoding="utf-8"))
        print("[build] using data/stats.json (updated %s)" % D.get("updated"))

    ASSETS.mkdir(exist_ok=True)
    for old in ASSETS.glob("*.svg"):
        old.unlink()

    def w(name, content):
        (ASSETS / name).write_text(content, encoding="utf-8")

    w("hero.svg", svg_hero(P))
    for i, c in enumerate(P["contacts"], 1):
        w(f"contact-{i}.svg", svg_tile(P, c["label"], c["value"], i))
    for key, title, tag in (("achievements", "Achievements", "UNLOCKED"), ("stack", "Tech Stack", "LOADOUT"),
                            ("highlights", "GitHub Highlights", "LIVE FEED"), ("connect", "Connect", "JACK IN")):
        w(f"section-{key}.svg", svg_section(P, title, tag))
    w("ach-top.svg", svg_ach_rule(P))
    w("ach-bottom.svg", svg_ach_caption(P))
    w("stack.svg", svg_stack(P))
    w("streak.svg", svg_streak(P, D))
    w("city.svg", svg_city(P, D))
    w("fish.svg", svg_fish(P, D))
    for i, c in enumerate(P["connect"], 1):
        w(f"connect-{i}.svg", svg_wide_button(P, c["label"], i))
    w("footer.svg", svg_footer(P))
    (ROOT / "README.md").write_text(readme(P, D), encoding="utf-8")
    print(f"[build] wrote README.md and {len(list(ASSETS.glob('*.svg')))} SVGs")


if __name__ == "__main__":
    main()
