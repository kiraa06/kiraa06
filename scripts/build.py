#!/usr/bin/env python3
"""Draw the SVG panels for the kiraa06 profile README.

    python scripts/build.py            # every panel
    python scripts/build.py --static   # skip the panels that need the GitHub API

The header, about, stack and divider panels come from the data in this file.
The GitHub stats and project cards read the GitHub API, and a scheduled
workflow rebuilds them so the numbers stay current.

Each panel is one SVG that carries both themes and picks one with a
prefers-color-scheme media query, so it works inside links (GitHub breaks a
<picture> that sits inside <a>). All text is drawn as glyph outlines (HarfBuzz
shaping, fontTools outlines), so nothing depends on a font loading.
Fonts: Syne, Manrope and JetBrains Mono, all SIL OFL 1.1 (fonts/OFL.txt).
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

try:  # use the OS trust store when it's available (local runs behind a proxy)
    import truststore

    truststore.inject_into_ssl()
except ImportError:
    pass

import requests
import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "assets"
USER = "kiraa06"
W = 900  # panel width in SVG units; GitHub scales it to the README column
PAD = 40

# light is the default; dark comes from the media query
THEMES = {
    "light": {
        "bg": "#FBF6EE", "ink": "#1F1A2E", "muted": "#5F596F", "faint": "#ABA49C",
        "rule": "#E4DBCB", "accent": "#CF5A2E", "facade": "#F4ECDF", "window": "#E8DFCF",
        "lit": "#CF5A2E", "zero": "#E8DFCF", "tile": "#F1E9DC", "mast": "#ABA49C",
    },
    "dark": {
        "bg": "#0B0A12", "ink": "#F8F3EA", "muted": "#A7A1B3", "faint": "#5E5870",
        "rule": "#272333", "accent": "#FF9A6B", "facade": "#100E18", "window": "#1C1927",
        "lit": "#FFB585", "zero": "#24202F", "tile": "#171521", "mast": "#272333",
    },
}

# ---------------------------------------------------------------- content

HEADER_TAG = "DEVOPS ENGINEER · BANGALORE"
HEADER_LINES = [
    "Professional on-call survivor. Amateur maker of gentle software.",
    "Firmly believes every dashboard should come with a Monet.",
]
HEADER_FOOT = "TEA · LOSSLESS AUDIO · WEEKEND RIDES"

# label, headline, line. All of it is on kiraa.life or in the GitHub bio.
ABOUT = [
    ("BY DAY", "On call.",
     "DevOps in Bangalore. I keep AWS and Kubernetes running, and I pick up when they don't."),
    ("AFTER HOURS", "Gentle software.",
     "Small tools for the way I work. Most of them end up talking to Claude."),
    ("OFF THE CLOCK", "Tea, mostly.",
     "Portable audio and lossless files. Weekends are a ride on the CB350 and somewhere new to eat."),
]

STACK = [
    ("CLOUD & PLATFORM", ["aws", "gcp", "azure", "kubernetes", "docker", "terraform", "ansible", "linux", "nginx"]),
    ("DELIVERY & OBSERVABILITY", ["jenkins", "githubactions", "git", "prometheus", "grafana"]),
    ("CODE & DATA", ["py", "go", "swift", "ts", "react", "nextjs", "fastapi", "bash", "postgres", "kafka", "sqlite"]),
]

# repo, label, one line. Stars, language and license come from the API.
PROJECTS = [
    ("daybreak", "BROWSER EXTENSION",
     "A calm morning brief on your new tab, written overnight from your mail, calendar, tickets and Slack."),
    ("sup-mem", "MEMORY FOR CODING AGENTS",
     "Memory for Claude Code, Codex and Gemini CLI that checks whether each memory actually helped."),
    ("keymaster", "MCP CREDENTIAL VAULT",
     "A local, encrypted vault with an MCP server. Your agent logs in by itself, and your passwords never touch the chat."),
    ("rwnd", "TERMINAL UI",
     "Pick up where you left off in Claude Code, Codex or Grok. A fast session picker with real titles, grouped by repo."),
    ("pointFlac", "iOS APP",
     "Hi-res FLAC for iPhone on a glass turntable. It only says Hi-Res when Hi-Res is what actually leaves the phone."),
    ("hermes-pin-agents", "AGENT PLUGIN",
     "Pin a Hermes chat and it becomes an agent with its own chat. Agents can @mention each other and hand work off."),
]

DIVIDERS = {"built": ("BUILT FOR MYSELF", "OPEN SOURCE")}

# ---------------------------------------------------------------- type


def num(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


class Font:
    def __init__(self, file: str, key: str):
        path = HERE / "fonts" / file
        self.name, self.key = file, key
        self.face = hb.Face(path.read_bytes())
        self.font = hb.Font(self.face)
        self.upem = self.face.upem
        tt = TTFont(path)
        self.glyphs = tt.getGlyphSet()
        self.order = tt.getGlyphOrder()
        self._d: dict[int, str] = {}

    def shape(self, text: str):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.font, buf, {"kern": True, "liga": True, "lnum": True})
        out = []
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            if info.codepoint == 0:
                raise SystemExit(f"{self.name} has no glyph for {text[info.cluster]!r} in {text!r}")
            out.append((info.codepoint, pos.x_advance, pos.x_offset, pos.y_offset))
        return out

    def width(self, text: str, size: float, track: float = 0.0) -> float:
        g = self.shape(text)
        return sum(a for _, a, _, _ in g) * size / self.upem + track * size * max(len(g) - 1, 0)

    def glyph_d(self, gid: int) -> str:
        """Outline in font units, y up. Empty for spaces."""
        if gid not in self._d:
            pen = SVGPathPen(self.glyphs, ntos=num)
            self.glyphs[self.order[gid]].draw(pen)
            self._d[gid] = pen.getCommands()
        return self._d[gid]


SYNE7 = Font("Syne-700.ttf", "s7")
SYNE8 = Font("Syne-800.ttf", "s8")
MAN4 = Font("Manrope-400.ttf", "m4")
MAN6 = Font("Manrope-600.ttf", "m6")
MAN5 = Font("Manrope-500.ttf", "m5")
MONO4 = Font("JetBrainsMono-400.ttf", "j4")
MONO5 = Font("JetBrainsMono-500.ttf", "j5")


def wrap(font: Font, text: str, size: float, maxw: float) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and font.width(trial, size) > maxw:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


# ---------------------------------------------------------------- canvas


class Canvas:
    """One SVG, both themes. Colors are token names that become CSS classes."""

    def __init__(self, w: float, h: float, label: str):
        self.w, self.h, self.label = w, h, label
        self.body: list[str] = []
        self.defs: dict[str, str] = {}
        self.css: list[str] = []

    def add(self, s: str) -> None:
        self.body.append(s)

    def rect(self, x, y, w, h, tok, extra="") -> None:
        self.add(f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" class="f-{tok}"{extra}/>')

    def line(self, x1, y1, x2, y2, tok, sw=1.0) -> None:
        self.add(f'<line x1="{num(x1)}" y1="{num(y1)}" x2="{num(x2)}" y2="{num(y2)}" '
                 f'class="s-{tok}" stroke-width="{num(sw)}"/>')

    def text(self, font: Font, s: str, x, y, size, tok, track=0.0, anchor="start") -> float:
        w = font.width(s, size, track)
        if anchor == "end":
            x -= w
        elif anchor == "middle":
            x -= w / 2
        k = size / font.upem
        uses, cx = [], x
        for gid, adv, xo, yo in font.shape(s):
            d = font.glyph_d(gid)
            if d:
                gidk = f"{font.key}{gid}"
                self.defs.setdefault(gidk, f'<path id="{gidk}" d="{d}"/>')
                uses.append(f'<use href="#{gidk}" transform="matrix({k:.5g} 0 0 {-k:.5g} {num(cx + xo * k)} {num(y - yo * k)})"/>')
            cx += adv * k + track * size
        self.add(f'<g class="f-{tok}">{"".join(uses)}</g>')
        return w

    def frame(self) -> None:
        self.rect(0.5, 0.5, self.w - 1, self.h - 1, "bg", ' stroke-width="1"')
        self.body[-1] = self.body[-1].replace('class="f-bg"', 'class="f-bg s-rule"')

    def eyebrow(self, x, y, text, right=None) -> None:
        self.line(x, y - 4, x + 22, y - 4, "accent", 1.5)
        self.text(MONO5, text, x + 34, y, 11.5, "accent", track=0.16)
        if right:
            self.text(MONO4, right, self.w - PAD, y, 11.5, "muted", track=0.16, anchor="end")

    def svg(self) -> str:
        def rules(t):
            return "".join(f".f-{k}{{fill:{v}}}.s-{k}{{stroke:{v}}}" for k, v in t.items())
        css = (rules(THEMES["light"]) + ".dk{display:none}"
               + "@media (prefers-color-scheme:dark){" + rules(THEMES["dark"])
               + ".dk{display:inline}.lt{display:none}}" + "".join(self.css))
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{num(self.w)}" height="{num(self.h)}" '
                f'viewBox="0 0 {num(self.w)} {num(self.h)}" role="img" aria-label="{escape(self.label)}">'
                f'<title>{escape(self.label)}</title><style>{css}</style>'
                f'<defs>{"".join(self.defs.values())}</defs>{"".join(self.body)}</svg>\n')


def save(name: str, c: Canvas) -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / f"{name}.svg").write_text(c.svg())


# ---------------------------------------------------------------- panels


def header() -> Canvas:
    c = Canvas(W, 290, "Kiran P Jose. DevOps engineer in Bangalore. " + " ".join(HEADER_LINES))
    c.frame()
    c.eyebrow(PAD, 64, HEADER_TAG)
    c.text(SYNE8, "Kiran P Jose", PAD - 3, 146, 66, "ink", track=-0.02)
    for i, line in enumerate(HEADER_LINES):
        c.text(MAN5, line, PAD, 190 + i * 27, 18.5, "muted")
    c.line(PAD, 238.5, W - PAD, 238.5, "rule")
    c.text(MONO4, HEADER_FOOT, PAD, 267, 11, "muted", track=0.14)
    c.text(MONO5, "KIRAA.LIFE ↗", W - PAD, 267, 11, "accent", track=0.14, anchor="end")
    building(c, x=W - PAD - 168, base=238)
    return c


def building(c: Canvas, x: float, base: float) -> None:
    """A small facade at night standing on the header rule. One window is on call."""
    w, h, cols, rows = 168, 178, 5, 7
    ww, wh, gx, gy = 18, 13, 14, 10
    top = base - h
    ox = x + (w - (cols * ww + (cols - 1) * gx)) / 2
    oy = top + 18
    lit = {(0, 1), (3, 0), (1, 3), (4, 4), (2, 5), (0, 6), (3, 6)}
    oncall = (2, 2)
    c.defs["glow"] = ('<filter id="glow" x="-150%" y="-150%" width="400%" height="400%">'
                      '<feGaussianBlur stdDeviation="7"/></filter>')
    c.css.append(
        "@keyframes beacon{0%,100%{opacity:.25}50%{opacity:1}}"
        "@keyframes oncall{0%,34%{opacity:0}40%,88%{opacity:1}94%,100%{opacity:0}}"
        ".beacon{animation:beacon 2.6s ease-in-out infinite}"
        ".oncall{animation:oncall 14s ease-in-out infinite}"
        "@media (prefers-reduced-motion:reduce){.beacon,.oncall{animation:none;opacity:1}}"
    )
    mx = x + w - 34
    c.line(mx, top, mx, top - 22, "mast", 1.5)
    c.add(f'<circle class="beacon f-accent" cx="{num(mx)}" cy="{num(top - 24)}" r="2.6"/>')
    c.rect(x, top, w, h, "facade")
    c.body[-1] = c.body[-1].replace('class="f-facade"', 'class="f-facade s-mast"')

    def glow(wx, wy, op):
        return (f'<rect class="dk f-lit" x="{num(wx - 3)}" y="{num(wy - 3)}" width="{ww + 6}" height="{wh + 6}" '
                f'opacity="{op}" filter="url(#glow)"/>')

    for r in range(rows):
        for col in range(cols):
            wx, wy = ox + col * (ww + gx), oy + r * (wh + gy)
            if (col, r) == oncall:
                c.rect(wx, wy, ww, wh, "window")
                c.add(f'<g class="oncall">{glow(wx, wy, .55)}<rect x="{num(wx)}" y="{num(wy)}" '
                      f'width="{ww}" height="{wh}" class="f-lit"/></g>')
            elif (col, r) in lit:
                c.add(glow(wx, wy, .35))
                c.rect(wx, wy, ww, wh, "lit", ' opacity=".88"')
            else:
                c.rect(wx, wy, ww, wh, "window")


def about() -> Canvas:
    top, ch = 84, 168
    h = top + ch + 22
    label = " ".join(f"{lab.title()}: {head} {line}" for lab, head, line in ABOUT)
    c = Canvas(W, h, label)
    c.frame()
    c.eyebrow(PAD, 58, "ABOUT", "HI, I'M KIRAN")
    cw = (W - 2 * PAD) / 3
    c.line(PAD, top + 0.5, W - PAD, top + 0.5, "rule")
    c.line(PAD, top + ch + 0.5, W - PAD, top + ch + 0.5, "rule")
    for k in (1, 2):
        c.line(PAD + k * cw + 0.5, top, PAD + k * cw + 0.5, top + ch, "rule")
    for i, (lab, head, line) in enumerate(ABOUT):
        x0 = PAD + i * cw
        ix = x0 + (0 if i == 0 else 24)
        maxw = cw - (24 if i else 0) - 20
        c.text(MONO5, lab, ix, top + 34, 11, "accent", track=0.16)
        c.text(SYNE7, head, ix - 1, top + 74, 25, "ink", track=-0.01)
        for j, ln in enumerate(wrap(MAN4, line, 14, maxw)[:3]):
            c.text(MAN4, ln, ix, top + 104 + j * 20, 14, "muted")
    return c


def icon(name: str, theme: str, x: float, y: float, size: float) -> str:
    raw = (HERE / "icons" / f"{name}-{theme}.svg").read_text()
    m = re.search(r'<g transform="translate\(0, 0\)">\s*(<svg.*</svg>)\s*</g>', raw, re.S)
    inner = m.group(1) if m else raw
    # skillicons' plain tile takes the panel's tile color; brand-colored tiles keep theirs
    inner = re.sub(r'<rect width="256" height="256" fill="#(?:242938|F4F2ED)" rx="60"\s*/>',
                   '<rect width="256" height="256" class="f-tile" rx="40"/>', inner, count=1, flags=re.I)
    inner = inner.replace('rx="60"', 'rx="40"')
    for i in set(re.findall(r'id="([^"]+)"', inner)):
        nid = f"{name}-{theme}-{i}"
        inner = (inner.replace(f'id="{i}"', f'id="{nid}"').replace(f"url(#{i})", f"url(#{nid})")
                 .replace(f'href="#{i}"', f'href="#{nid}"'))
    inner = inner.replace('width="256" height="256"', f'width="{num(size)}" height="{num(size)}"', 1)
    return inner.replace("<svg ", f'<svg x="{num(x)}" y="{num(y)}" ', 1)


def stack() -> Canvas:
    top, rh = 86, 66
    h = top + len(STACK) * rh + 26
    label = "Stack. " + " ".join(f"{lab.title()}: {', '.join(ids)}." for lab, ids in STACK)
    c = Canvas(W, h, label)
    c.frame()
    c.eyebrow(PAD, 58, "STACK", "WHAT I USE EVERY WEEK")
    size, gap, ix = 40, 14, 284
    light, dark = [], []
    for r, (lab, ids) in enumerate(STACK):
        y0 = top + r * rh
        c.line(PAD, y0 + 0.5, W - PAD, y0 + 0.5, "rule")
        c.text(MONO5, lab, PAD, y0 + rh / 2 + 4, 11, "muted", track=0.14)
        for k, name in enumerate(ids):
            x, y = ix + k * (size + gap), y0 + (rh - size) / 2
            light.append(icon(name, "light", x, y, size))
            dark.append(icon(name, "dark", x, y, size))
    c.add(f'<g class="lt">{"".join(light)}</g><g class="dk">{"".join(dark)}</g>')
    c.line(PAD, top + len(STACK) * rh + 0.5, W - PAD, top + len(STACK) * rh + 0.5, "rule")
    return c


def divider(key: str) -> Canvas:
    left, right = DIVIDERS[key]
    c = Canvas(W, 44, left.title())
    y = 27
    c.line(0, y - 4, 22, y - 4, "accent", 1.5)
    lw = c.text(MONO5, left, 34, y, 11.5, "accent", track=0.16)
    rw = MONO4.width(right, 11.5, 0.16)
    c.line(34 + lw + 16, y - 4, W - rw - 16, y - 4, "rule")
    c.text(MONO4, right, W, y, 11.5, "muted", track=0.16, anchor="end")
    return c


# ---------------------------------------------------------------- live data

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalCommitContributions totalPullRequestContributions totalRepositoryContributions
      contributionCalendar { totalContributions weeks { contributionDays { date contributionCount } } }
      commitContributionsByRepository(maxRepositories: 25) {
        repository { name nameWithOwner isPrivate owner { login } }
        contributions { totalCount }
      }
    }
    repositories(ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false, first: 100) {
      nodes { name stargazerCount primaryLanguage { name } licenseInfo { spdxId } }
    }
  }
}
"""


def token() -> str:
    for k in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(k):
            return os.environ[k]
    return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True).stdout.strip()


def fetch() -> dict:
    r = requests.post("https://api.github.com/graphql", timeout=60,
                      json={"query": QUERY, "variables": {"login": USER}},
                      headers={"Authorization": f"bearer {token()}"})
    r.raise_for_status()
    body = r.json()
    if body.get("errors"):
        raise SystemExit(f"GitHub API error: {body['errors']}")
    return body["data"]["user"]


def stats(user: dict) -> Canvas:
    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    weeks = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in cal["weeks"]]
    recent = weeks[-26:]
    active = sum(1 for d in days if d["contributionCount"])
    # public repos only, so a local build never prints a private repo's name
    by_repo = []
    for e in cc["commitContributionsByRepository"]:
        repo = e["repository"]
        if repo["isPrivate"]:
            continue
        name = repo["name"] if repo["owner"]["login"] == USER else repo["nameWithOwner"]
        by_repo.append((name, e["contributions"]["totalCount"]))
    by_repo.sort(key=lambda kv: -kv[1])
    by_repo = by_repo[:5]

    figures = [
        (f"{cal['totalContributions']:,}", "CONTRIBUTIONS"),
        (f"{cc['totalCommitContributions']:,}", "COMMITS"),
        (f"{cc['totalPullRequestContributions']:,}", "PULL REQUESTS"),
        (f"{cc['totalRepositoryContributions']:,}", "NEW REPOS"),
    ]
    label = ("On GitHub, last 12 months: " + ", ".join(f"{v} {k.lower()}" for v, k in figures)
             + ". Commits by repo: " + ", ".join(f"{n} {v}" for n, v in by_repo) + ".")
    rows_h = 22 * len(by_repo)
    h = max(334, 226 + rows_h + 30)
    c = Canvas(W, h, label)
    c.frame()
    c.eyebrow(PAD, 58, "ON GITHUB · LAST 12 MONTHS", f"{active} ACTIVE DAYS")
    colw = (W - 2 * PAD) / 4
    for i, (v, k) in enumerate(figures):
        x = PAD + i * colw
        c.text(SYNE8, v, x - 1, 124, 46, "ink", track=-0.02)
        c.text(MONO5, k, x, 150, 10.5, "muted", track=0.16)
    c.line(PAD, 180.5, W - PAD, 180.5, "rule")

    # weekly bars
    c.text(MONO5, "WEEKLY, LAST 26 WEEKS", PAD, 212, 10.5, "muted", track=0.16)
    bx, bw, area, gap = PAD, 400, 70, 4
    barw = (bw - gap * (len(recent) - 1)) / len(recent)
    peak = max(recent) or 1
    base = 304
    for i, v in enumerate(recent):
        x = bx + i * (barw + gap)
        if v:
            hh = max(3, area * (v / peak) ** 0.6)  # soften spikes so quiet weeks still read
            c.rect(x, base - hh, barw, hh, "accent")
        else:
            c.rect(x, base - 2, barw, 2, "zero")
    c.text(MONO4, f"PEAK {peak}", bx + bw, 212, 10.5, "faint", track=0.12, anchor="end")

    # commits by repo
    lx = 488
    rw = W - PAD - lx
    c.text(MONO5, "COMMITS BY REPO", lx, 212, 10.5, "muted", track=0.16)
    top_v = by_repo[0][1] if by_repo else 1
    namew = 150
    for i, (n, v) in enumerate(by_repo):
        y = 238 + i * 22
        c.text(MAN6, n, lx, y + 4, 13, "ink")
        bar = (rw - namew - 44) * v / top_v
        c.rect(lx + namew, y - 5, max(bar, 2), 8, "accent" if i == 0 else "muted",
               '' if i == 0 else ' opacity=".55"')
        c.text(MONO4, f"{v}", W - PAD, y + 4, 11, "muted", anchor="end")
    return c


def card(repo: dict, label: str, desc: str) -> Canvas:
    cw, ch = 441, 196
    name = repo["name"]
    c = Canvas(cw, ch, f"{name}: {desc}")
    c.frame()
    c.text(MONO5, label, 24, 40, 10.5, "accent", track=0.16)
    c.text(SYNE7, name, 23, 80, 27, "ink", track=-0.01)
    lines = wrap(MAN4, desc, 14, cw - 48)
    if len(lines) > 2:
        raise SystemExit(f"{name}: description wraps to {len(lines)} lines, keep it to 2")
    for j, line in enumerate(lines):
        c.text(MAN4, line, 24, 110 + j * 20.5, 14, "muted")
    c.line(24, ch - 44.5, cw - 24, ch - 44.5, "rule")
    bits = [(repo.get("primaryLanguage") or {}).get("name", "").upper()]
    stars = repo["stargazerCount"]
    if stars:
        bits.append(f"{stars} STAR{'S' if stars != 1 else ''}")
    spdx = (repo.get("licenseInfo") or {}).get("spdxId")
    if spdx and spdx != "NOASSERTION":
        bits.append(spdx)
    c.text(MONO4, "  ·  ".join(b for b in bits if b), 24, ch - 18, 10.5, "muted", track=0.14)
    c.text(MONO5, "↗", cw - 24, ch - 18, 13, "accent", anchor="end")
    return c


# ---------------------------------------------------------------- main


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--static", action="store_true", help="skip panels that need the GitHub API")
    args = ap.parse_args()
    save("header", header())
    save("about", about())
    save("stack", stack())
    for key in DIVIDERS:
        save(f"divider-{key}", divider(key))
    if args.static:
        return
    user = fetch()
    repos = {r["name"]: r for r in user["repositories"]["nodes"]}
    missing = [p for p, _, _ in PROJECTS if p not in repos]
    if missing:
        raise SystemExit(f"not public or not found: {missing}")
    save("stats", stats(user))
    for name, label, desc in PROJECTS:
        save(f"project-{name}", card(repos[name], label, desc))
    print(f"built {len(list(OUT.glob('*.svg')))} panels")


if __name__ == "__main__":
    sys.exit(main())
