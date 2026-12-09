#!/usr/bin/env python3
"""Draw the SVG panels for the kiraa06 profile README.

    python scripts/build.py            # every panel
    python scripts/build.py --static   # skip the panels that need the GitHub API

The header, about, stack, divider, outro and link panels come from the data in this file.
The GitHub stats and project cards read the GitHub API, and a scheduled
workflow rebuilds them so the numbers stay current.

Style: monochrome noir with a single typeface, Geist Mono 300/400/500
(SIL OFL 1.1, fonts/OFL.txt). The panels stay black in both GitHub themes.
All text is drawn as glyph outlines (HarfBuzz shaping, fontTools outlines),
so nothing depends on a font loading inside an <img>.
Brand icons come from Simple Icons, CC0 (icons/SOURCE.txt).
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

NOIR = {
    "bg": "#0A0A0A",      # panel
    "ink": "#EDEDED",     # names, numbers, headlines
    "hi": "#FFFFFF",      # cursor, on-call window, beacon
    "muted": "#8E8E8E",   # body text, labels
    "faint": "#525252",   # comments, secondary bars
    "rule": "#1F1F1F",    # hairlines
    "edge": "#2B2B2B",    # panel frame, building outline
    "facade": "#0E0E0E",
    "window": "#161616",
    "lit": "#CFCFCF",
    "zero": "#1A1A1A",    # empty weeks
    "icon": "#B4B4B4",
}

# ---------------------------------------------------------------- content

HEADER_TAG = "// devops engineer · bangalore"
HEADER_NAME = "kiran p jose"
HEADER_LINES = [
    "Professional on-call survivor. Amateur maker of gentle software.",
    "Firmly believes every dashboard should come with a Monet.",
]
HEADER_FOOT = "tea · lossless audio · weekend rides"

# label, headline, line. All of it is on kiraa.life or in the GitHub bio.
ABOUT = [
    ("by day", "on call.",
     "DevOps in Bangalore. I keep AWS and Kubernetes running, and I pick up when they don't."),
    ("after hours", "gentle software.",
     "Small tools for the way I work. Most of them end up talking to Claude."),
    ("off the clock", "tea, mostly.",
     "Portable audio and lossless files. Weekends are a ride on the CB350 and somewhere new to eat."),
]

STACK = [
    ("cloud & platform", ["amazonwebservices", "googlecloud", "microsoftazure", "kubernetes", "docker",
                          "terraform", "ansible", "linux", "nginx"]),
    ("delivery & observability", ["jenkins", "githubactions", "git", "prometheus", "grafana"]),
    ("code & data", ["python", "go", "swift", "typescript", "react", "nextdotjs", "fastapi", "gnubash",
                     "postgresql", "apachekafka", "sqlite"]),
]

# repo, label, one line. Stars, language and license come from the API.
PROJECTS = [
    ("daybreak", "browser extension",
     "A calm morning brief on your new tab, written overnight from your mail, calendar, tickets and Slack."),
    ("sup-mem", "memory for coding agents",
     "Memory for Claude Code, Codex and Gemini CLI that checks whether each memory actually helped."),
    ("keymaster", "mcp credential vault",
     "A local, encrypted vault with an MCP server. Your agent logs in by itself, and your passwords never touch the chat."),
    ("rwnd", "terminal ui",
     "Pick up where you left off in Claude Code, Codex or Grok. A fast session picker with real titles."),
    ("pointFlac", "ios app",
     "Hi-res FLAC for iPhone on a glass turntable. It only says Hi-Res when Hi-Res is what leaves the phone."),
    ("hermes-pin-agents", "agent plugin",
     "Pin a Hermes chat and it becomes an agent with its own chat. Agents can @mention each other."),
]

DIVIDERS = {"built": ("// built for myself", "open source")}

OUTRO_LINES = [
    "If you want to talk about Kubernetes, cloud bills,",
    "lossless audio or a good place to eat, say hi.",
]
# file name, label. The README links each button.
LINKS = [("link-site", "kiraa.life"), ("link-linkedin", "linkedin"), ("link-email", "email")]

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
        hb.shape(self.font, buf, {"kern": True, "liga": False, "calt": False})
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


LIGHT = Font("GeistMono-300.ttf", "l")
REG = Font("GeistMono-400.ttf", "r")
MED = Font("GeistMono-500.ttf", "m")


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
    """One SVG. Colors are NOIR token names that become CSS classes."""

    def __init__(self, w: float, h: float, label: str):
        self.w, self.h, self.label = w, h, label
        self.body: list[str] = []
        self.defs: dict[str, str] = {}
        self.css: list[str] = []

    def add(self, s: str) -> None:
        self.body.append(s)

    def rect(self, x, y, w, h, tok, extra="", stroke=None) -> None:
        cls = f"f-{tok}" + (f" s-{stroke}" if stroke else "")
        self.add(f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" class="{cls}"{extra}/>')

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
                uses.append(f'<use href="#{gidk}" transform="matrix({k:.5g} 0 0 {-k:.5g} '
                            f'{num(cx + xo * k)} {num(y - yo * k)})"/>')
            cx += adv * k + track * size
        self.add(f'<g class="f-{tok}">{"".join(uses)}</g>')
        return w

    def frame(self, grain=0.06) -> None:
        self.add(f'<rect x=".5" y=".5" width="{num(self.w - 1)}" height="{num(self.h - 1)}" '
                 f'class="f-bg s-edge" stroke-width="1"/>')
        if grain:
            self.grain(grain)

    def grain(self, opacity) -> None:
        """Film grain on the background, under everything drawn after it."""
        self.defs["grain"] = ('<filter id="grain" x="0" y="0" width="100%" height="100%">'
                              '<feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" stitchTiles="stitch"/>'
                              '<feColorMatrix values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 1.4 -.45"/></filter>')
        self.add(f'<rect x="1" y="1" width="{num(self.w - 2)}" height="{num(self.h - 2)}" '
                 f'filter="url(#grain)" opacity="{opacity}"/>')

    def eyebrow(self, x, y, text, right=None) -> None:
        self.text(REG, text, x, y, 12, "muted", track=0.02)
        if right:
            self.text(REG, right, self.w - PAD, y, 12, "faint", track=0.02, anchor="end")

    def svg(self) -> str:
        css = "".join(f".f-{k}{{fill:{v}}}.s-{k}{{stroke:{v}}}" for k, v in NOIR.items())
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{num(self.w)}" height="{num(self.h)}" '
                f'viewBox="0 0 {num(self.w)} {num(self.h)}" role="img" aria-label="{escape(self.label)}">'
                f'<title>{escape(self.label)}</title><style>{css}{"".join(self.css)}</style>'
                f'<defs>{"".join(self.defs.values())}</defs>{"".join(self.body)}</svg>\n')


def save(name: str, c: Canvas) -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / f"{name}.svg").write_text(c.svg())


# ---------------------------------------------------------------- panels


def header() -> Canvas:
    c = Canvas(W, 300, f"{HEADER_NAME}. DevOps engineer in Bangalore. " + " ".join(HEADER_LINES))
    c.frame()
    c.eyebrow(PAD, 62, HEADER_TAG)
    size, base = 66, 152
    nw = c.text(MED, HEADER_NAME, PAD - 3, base, size, "ink", track=-0.045)
    # a block cursor after the name
    c.css.append("@keyframes blink{0%,55%{opacity:1}56%,100%{opacity:0}}"
                 ".cursor{animation:blink 1.15s steps(1) infinite}"
                 "@media (prefers-reduced-motion:reduce){.cursor{animation:none}}")
    c.add(f'<rect class="cursor f-hi" x="{num(PAD - 3 + nw + 12)}" y="{num(base - size * 0.72)}" '
          f'width="{num(size * 0.36)}" height="{num(size * 0.76)}"/>')
    for i, line in enumerate(HEADER_LINES):
        c.text(LIGHT, line, PAD, 198 + i * 25, 15.5, "muted")
    c.line(PAD, 256.5, W - PAD, 256.5, "rule")
    c.text(REG, HEADER_FOOT, PAD, 283, 11.5, "faint", track=0.02)
    c.text(REG, "kiraa.life ↗", W - PAD, 283, 11.5, "ink", track=0.02, anchor="end")
    building(c, x=W - PAD - 160, base=256)
    return c


def building(c: Canvas, x: float, base: float) -> None:
    """Bangalore at night, in black and white. One window is on call."""
    w, h, cols, rows = 160, 186, 5, 8
    ww, wh, gx, gy = 16, 11, 13, 9
    top = base - h
    ox = x + (w - (cols * ww + (cols - 1) * gx)) / 2
    oy = top + 16
    lit = {(0, 1), (3, 0), (1, 3), (4, 4), (2, 6), (0, 7), (3, 7)}
    oncall = (2, 2)
    c.defs["glow"] = ('<filter id="glow" x="-150%" y="-150%" width="400%" height="400%">'
                      '<feGaussianBlur stdDeviation="6"/></filter>')
    c.css.append(
        "@keyframes beacon{0%,100%{opacity:.2}50%{opacity:1}}"
        "@keyframes oncall{0%,34%{opacity:0}40%,88%{opacity:1}94%,100%{opacity:0}}"
        ".beacon{animation:beacon 2.6s ease-in-out infinite}"
        ".oncall{animation:oncall 14s ease-in-out infinite}"
        "@media (prefers-reduced-motion:reduce){.beacon,.oncall{animation:none;opacity:1}}"
    )
    mx = x + w - 30
    c.line(mx, top, mx, top - 22, "edge", 1.5)
    c.add(f'<circle class="beacon f-hi" cx="{num(mx)}" cy="{num(top - 24)}" r="2.4"/>')
    c.rect(x, top, w, h, "facade", stroke="edge")

    def glow(wx, wy, op):
        return (f'<rect class="f-hi" x="{num(wx - 3)}" y="{num(wy - 3)}" width="{ww + 6}" height="{wh + 6}" '
                f'opacity="{op}" filter="url(#glow)"/>')

    for r in range(rows):
        for col in range(cols):
            wx, wy = ox + col * (ww + gx), oy + r * (wh + gy)
            if (col, r) == oncall:
                c.rect(wx, wy, ww, wh, "window")
                c.add(f'<g class="oncall">{glow(wx, wy, .45)}<rect x="{num(wx)}" y="{num(wy)}" '
                      f'width="{ww}" height="{wh}" class="f-hi"/></g>')
            elif (col, r) in lit:
                c.add(glow(wx, wy, .18))
                c.rect(wx, wy, ww, wh, "lit", ' opacity=".8"')
            else:
                c.rect(wx, wy, ww, wh, "window")


def about() -> Canvas:
    top = 88
    cw = (W - 2 * PAD) / 3
    bodies = [wrap(LIGHT, line, 13.5, cw - (24 if i else 0) - 22) for i, (_, _, line) in enumerate(ABOUT)]
    nlines = max(len(b) for b in bodies)
    ch = 108 + nlines * 21
    h = top + ch + 26
    label = " ".join(f"{lab.title()}: {head} {line}" for lab, head, line in ABOUT)
    c = Canvas(W, h, label)
    c.frame()
    c.eyebrow(PAD, 58, "// about", "whoami")
    c.line(PAD, top + 0.5, W - PAD, top + 0.5, "rule")
    c.line(PAD, top + ch + 0.5, W - PAD, top + ch + 0.5, "rule")
    for k in (1, 2):
        c.line(PAD + k * cw + 0.5, top, PAD + k * cw + 0.5, top + ch, "rule")
    for i, (lab, head, _) in enumerate(ABOUT):
        ix = PAD + i * cw + (0 if i == 0 else 24)
        c.text(REG, f"// {lab}", ix, top + 36, 11.5, "faint", track=0.02)
        c.text(MED, head, ix - 1, top + 76, 23, "ink", track=-0.03)
        for j, ln in enumerate(bodies[i]):
            c.text(LIGHT, ln, ix, top + 108 + j * 21, 13.5, "muted")
    return c


def icon_title(slug: str) -> str:
    return re.search(r"<title>(.*?)</title>", (HERE / "icons" / f"{slug}.svg").read_text()).group(1)


def icon(slug: str, x: float, y: float, size: float) -> str:
    raw = (HERE / "icons" / f"{slug}.svg").read_text()
    d = re.search(r'<path d="([^"]+)"', raw).group(1)
    return (f'<path class="f-icon" transform="translate({num(x)} {num(y)}) scale({size / 24:.5g})" d="{d}">'
            f'<title>{escape(icon_title(slug))}</title></path>')


def stack() -> Canvas:
    top, rh = 88, 64
    h = top + len(STACK) * rh + 28
    label = "Stack. " + " ".join(f"{lab}: {', '.join(icon_title(s) for s in ids)}." for lab, ids in STACK)
    c = Canvas(W, h, label)
    c.frame()
    c.eyebrow(PAD, 58, "// stack", "what i use every week")
    size, step, ix = 24, 50, 300
    for r, (lab, ids) in enumerate(STACK):
        y0 = top + r * rh
        c.line(PAD, y0 + 0.5, W - PAD, y0 + 0.5, "rule")
        c.text(REG, lab, PAD, y0 + rh / 2 + 4, 12, "muted", track=0.02)
        for k, slug in enumerate(ids):
            c.add(icon(slug, ix + k * step, y0 + (rh - size) / 2, size))
    c.line(PAD, top + len(STACK) * rh + 0.5, W - PAD, top + len(STACK) * rh + 0.5, "rule")
    return c


def divider(key: str) -> Canvas:
    left, right = DIVIDERS[key]
    c = Canvas(W, 44, left.strip("/ "))
    y = 27
    lw = c.text(REG, left, 0, y, 12, "muted", track=0.02)
    rw = REG.width(right, 12, 0.02)
    c.line(lw + 16, y - 4.5, W - rw - 16, y - 4.5, "edge")
    c.text(REG, right, W, y, 12, "faint", track=0.02, anchor="end")
    return c


def outro() -> Canvas:
    h = 88 + 25 * len(OUTRO_LINES) + 22
    c = Canvas(W, h, " ".join(OUTRO_LINES))
    c.frame()
    c.eyebrow(PAD, 58, "// say hi", "bangalore · ist")
    for i, line in enumerate(OUTRO_LINES):
        c.text(LIGHT, line, PAD, 100 + i * 25, 15.5, "muted")
    return c


def button(label: str) -> Canvas:
    size, padx, h = 13, 20, 44
    text = f"{label} ↗"
    w = REG.width(text, size, 0.02) + 2 * padx
    c = Canvas(round(w), h, label)
    c.frame(grain=0)
    c.text(REG, text, padx, h / 2 + 4.5, size, "ink", track=0.02)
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
        (f"{cal['totalContributions']:,}", "contributions"),
        (f"{cc['totalCommitContributions']:,}", "commits"),
        (f"{cc['totalPullRequestContributions']:,}", "pull requests"),
        (f"{cc['totalRepositoryContributions']:,}", "new repos"),
    ]
    label = ("On GitHub, last 12 months: " + ", ".join(f"{v} {k}" for v, k in figures)
             + ". Commits by repo: " + ", ".join(f"{n} {v}" for n, v in by_repo) + ".")
    h = max(338, 232 + 22 * len(by_repo) + 30)
    c = Canvas(W, h, label)
    c.frame()
    c.eyebrow(PAD, 58, "// on github · last 12 months", f"{active} active days")
    colw = (W - 2 * PAD) / 4
    for i, (v, k) in enumerate(figures):
        x = PAD + i * colw
        c.text(MED, v, x - 2, 126, 46, "ink", track=-0.05)
        c.text(REG, k, x, 152, 11.5, "muted", track=0.02)
    c.line(PAD, 182.5, W - PAD, 182.5, "rule")

    # weekly bars
    c.text(REG, "weekly, last 26 weeks", PAD, 214, 11.5, "muted", track=0.02)
    bx, bw, area, gap = PAD, 400, 70, 4
    barw = (bw - gap * (len(recent) - 1)) / len(recent)
    peak = max(recent) or 1
    base = 308
    for i, v in enumerate(recent):
        x = bx + i * (barw + gap)
        if v:
            hh = max(3, area * (v / peak) ** 0.6)  # soften spikes so quiet weeks still read
            c.rect(x, base - hh, barw, hh, "ink" if v == peak else "muted")
        else:
            c.rect(x, base - 2, barw, 2, "zero")
    c.text(REG, f"peak {peak}", bx + bw, 214, 11.5, "faint", track=0.02, anchor="end")

    # commits by repo
    lx = 488
    rw = W - PAD - lx
    c.text(REG, "commits by repo", lx, 214, 11.5, "muted", track=0.02)
    top_v = by_repo[0][1] if by_repo else 1
    namew = 150
    for i, (n, v) in enumerate(by_repo):
        y = 242 + i * 22
        c.text(REG, n, lx, y + 4, 12.5, "ink" if i == 0 else "muted")
        bar = (rw - namew - 44) * v / top_v
        c.rect(lx + namew, y - 4, max(bar, 2), 6, "ink" if i == 0 else "faint")
        c.text(REG, f"{v}", W - PAD, y + 4, 11.5, "muted", anchor="end")
    return c


def card(repo: dict, label: str, desc: str) -> Canvas:
    cw = 441
    name = repo["name"]
    lines = wrap(LIGHT, desc, 13, cw - 48)
    if len(lines) > 3:
        raise SystemExit(f"{name}: description wraps to {len(lines)} lines, keep it to 3")
    ch = 212
    c = Canvas(cw, ch, f"{name}: {desc}")
    c.frame()
    c.text(REG, f"// {label}", 24, 40, 11.5, "faint", track=0.02)
    c.text(MED, name, 23, 78, 25, "ink", track=-0.04)
    for j, line in enumerate(lines):
        c.text(LIGHT, line, 24, 108 + j * 19.5, 13, "muted")
    c.line(24, ch - 44.5, cw - 24, ch - 44.5, "rule")
    bits = [(repo.get("primaryLanguage") or {}).get("name", "").lower()]
    stars = repo["stargazerCount"]
    if stars:
        bits.append(f"{stars} star{'s' if stars != 1 else ''}")
    spdx = (repo.get("licenseInfo") or {}).get("spdxId")
    if spdx and spdx != "NOASSERTION":
        bits.append(spdx.lower())
    c.text(REG, "  ·  ".join(b for b in bits if b), 24, ch - 18, 11.5, "muted", track=0.02)
    c.text(REG, "↗", cw - 24, ch - 18, 13, "ink", anchor="end")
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
    save("outro", outro())
    for name, label in LINKS:
        save(name, button(label))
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
