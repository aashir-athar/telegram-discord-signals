# -*- coding: utf-8 -*-
"""Signal chart, storyline map and report chart (matplotlib).  Dashboard "Scoreboard" theme.

DESIGN IDEA - "the scoreboard frame"
    The dashboard says the desk is a scoreboard and R is the only score.  These pictures are the same board, frozen for
    Discord: warm carbon surfaces lit by one gold lamp, Bebas Neue for every headline and figure, Inter for reading,
    mint = buy, vermilion = sell, always with an arrow and a word as well.  The loud move is the PRICE LADDER on the
    right edge: every number of the picture (start, stop, entry, targets, now) sits on one ruler, in one font, in
    the order price meets them.  Candles stay quiet so the ladder can speak.

    Every picture reads in three layers (the same as the dashboard plates):
        1. glance  - header + big numbers.  Readable as a thumbnail, because Discord shrinks the picture.
        2. scan    - the chart: direct labels, no legend to look up.
        3. detail  - the story in plain words, and how to read the map.

    Colours are the dashboard's own tokens (dark = default, light with MSNR_CHART_THEME=light).  Text colours are nudged
    until they pass WCAG AA (4.5:1) on their plate.  Fonts live in ./fonts (Bebas Neue + Inter, both SIL OFL) so the
    pictures look the same on every machine.  Without them the code falls back to any condensed font it finds.

Public names other files use:   fmt, render_signal, render_map, render_equity
Handy for copy:                  story_parts, level_phrase
"""
from __future__ import annotations

import logging
import math
import os
import re
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager as fm
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.colors import to_hex, to_rgb
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Circle, PathPatch, Polygon, Rectangle
from matplotlib.path import Path as MPath

try:                                                      # the bot's own config (optional: only for colour remapping)
    import msnr_config as C
except Exception:                                         # pragma: no cover
    C = None
try:
    from msnr_utils import to_ny, ts_to_utc  # noqa: F401  (to_ny kept for files that import it from here)
except Exception:                                         # pragma: no cover
    from datetime import datetime, timezone

    def ts_to_utc(ts):
        return datetime.fromtimestamp(float(ts), tz=timezone.utc)

    def to_ny(ts):
        return ts_to_utc(ts)

K = getattr(C, "COL", None) or {}
BRAND = getattr(C, "BRAND_LINE", "XAU/Mind  ·  Not financial advice")


# =======================================================================================
#  NUMBERS AND WORDS
# =======================================================================================
def fmt(v, digits: int = 2) -> str:
    """Price as text with thousands commas, e.g. 2,345.60  (used by msnr_storyline and msnr_analysis)."""
    try:
        return f"{float(v):,.{int(digits)}f}"
    except (TypeError, ValueError):
        return "-"


_fmt = fmt


def _signed(v: float, digits: int = 1, unit: str = "") -> str:
    """+2.2R / −1.0R  (a real minus sign, so it lines up with the plus)."""
    s = f"{abs(v):.{digits}f}{unit}"
    return ("+" if v > 0 else "−" if v < 0 else "") + s


def _clean(s) -> str:
    return " ".join(str(s or "").replace("**", "").replace("`", "").split())


def _cap(s: str) -> str:
    s = str(s or "")
    return s[:1].upper() + s[1:]


def _tf_label(tf: str) -> str:
    t = (tf or "").strip()
    if t.lower() in ("monthly", "weekly", "daily"):
        return t.capitalize()
    return t.upper().replace(" ", "")


def story_parts(words: str) -> dict:
    """'weekly support (was resistance) at 1.29442 + trendline'  ->
       {tf:'Weekly', kind:'Support', flip:'was resistance', price:'1.29442', notes:['Trendline']}
    The dashboard (dashboard.html, storyParts) splits the same text the same way."""
    s = " ".join(str(words or "").split())
    m = re.match(r"^(monthly|weekly|daily|\d+\s?[hmd]|[hmdw]\d+|mn1)\b[\s,:-]*", s, re.I)
    tf = ""
    if m:
        tf, s = m.group(1), s[m.end():]
    toks = [t.strip() for t in re.split(r"\s*[·+]\s*", s) if t.strip()]
    main, extra = (toks[0] if toks else ""), toks[1:]
    price = flip = ""
    mm = re.match(r"^(.*?)\s*\(was (support|resistance)\)(?:\s+at\s+([\d.,]+))?$", main, re.I)
    if mm:
        kind, flip, price = mm.group(1), "was " + mm.group(2).lower(), mm.group(3) or ""
    else:
        mm = re.match(r"^(.*?)\s+at\s+([\d.,]+)$", main, re.I)
        if mm:
            kind, price = mm.group(1), mm.group(2)
        else:
            mm = re.match(r"^(.*?),\s*now (support|resistance)$", main, re.I)
            kind, flip = (mm.group(1), "now " + mm.group(2).lower()) if mm else (main, "")
    return dict(tf=_tf_label(tf), kind=_cap(kind.strip()), flip=flip, price=price, notes=[_cap(e) for e in extra])


def level_phrase(words: str, notes: bool = True) -> str:
    """One clean line: 'Weekly support (was resistance) · Retest 2'.  The price is left out on purpose (it has its own tag)."""
    p = story_parts(words)
    kind = p["kind"].lower() if p["tf"] else p["kind"]
    kind = re.sub(r"^(sbr|rbs|a(?= level)|v(?= level))\b", lambda m: m.group(1).upper(), kind, flags=re.I)   # names keep capitals
    head = (p["tf"] + " " + kind).strip()
    if p["flip"]:
        head += f" ({p['flip']})"
    if notes and p["notes"]:
        head += " · " + " · ".join(p["notes"])
    return _cap(head)


STEP_NAME = {1: "The move has just started", 2: "The move is in the middle", 3: "The move is near its end"}


# =======================================================================================
#  FONTS   Bebas Neue (display, labels, figures) + Inter (reading).  Bundled in ./fonts.
# =======================================================================================
_HERE = Path(__file__).resolve().parent


def _register_fonts() -> None:
    dirs = [_HERE / "fonts", _HERE]
    if os.environ.get("MSNR_FONT_DIR"):
        dirs.insert(0, Path(os.environ["MSNR_FONT_DIR"]))
    for d in dirs:
        try:
            for p in sorted(list(d.glob("*.ttf")) + list(d.glob("*.otf"))):
                fm.fontManager.addfont(str(p))
        except Exception:
            pass


logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)   # 'no weight medium in DejaVu' is not news
_register_fonts()
_HAVE = {f.name for f in fm.fontManager.ttflist}
_CONDENSED = ["Bebas Neue", "Bebas Neue Pro", "League Gothic", "Oswald", "Anton", "Antonio", "Fjalla One",
              "Barlow Condensed", "Roboto Condensed", "Arial Narrow", "Liberation Sans Narrow", "Impact"]
SANS = [n for n in ("Inter", "Segoe UI Variable Text", "Segoe UI", "SF Pro Text", "Helvetica Neue", "Arial") if n in _HAVE] + ["DejaVu Sans"]
_DISP_FOUND = [n for n in _CONDENSED if n in _HAVE]
DISP = _DISP_FOUND + SANS
DSC = 1.0 if _DISP_FOUND else 0.80            # no condensed face at all: shrink display sizes so layouts still fit


# =======================================================================================
#  DESIGN TOKENS   the dashboard's own values (dashboard.html :root), then semantic names
# =======================================================================================
_DARK = dict(bg="#110C06", card="#1C1710", card2="#272019", text="#F5F0EA", muted="#C1B9B0", faint="#A59D94",
             gold="#FFC62F", ink="#1C1105", buy="#44F088", sell="#FE766A", info="#69C6FA", warn="#FEA15D",
             violet="#C99CFC", up="#46D684", upf="#0E4C2A", dn="#A49D95", dnf="#46413C", hair="#FFF6E6")
_LIGHT = dict(bg="#F8F0E5", card="#FEFCF9", card2="#F3EADE", text="#1B130A", muted="#4F463B", faint="#665D53",
              gold="#D07803", ink="#1E1006", buy="#00743E", sell="#C4111A", info="#006A9E", warn="#9F5102",
              violet="#7641A7", up="#058B4C", upf="#BDE7C9", dn="#7A736C", dnf="#E0DAD2", hair="#281C0A")
P = _LIGHT if os.environ.get("MSNR_CHART_THEME", "dark").lower().startswith("l") else _DARK
DARK = P is _DARK


def _mix(a: str, b: str, t: float) -> str:
    ra, rb = to_rgb(a), to_rgb(b)
    return to_hex(tuple(x * (1 - t) + y * t for x, y in zip(ra, rb)))


def _lum(c: str) -> float:
    r, g, b = [(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4) for v in to_rgb(c)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: str, b: str) -> float:
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _legible(fg: str, bg: str, ratio: float = 4.5) -> str:
    """Nudge a text colour towards white (or black on a light plate) until it passes WCAG AA on that plate."""
    target = "#ffffff" if _lum(bg) < 0.5 else "#000000"
    col = fg
    for _ in range(24):
        if _contrast(col, bg) >= ratio:
            return col
        col = _mix(col, target, 0.07)
    return col


BG, CARD, CARD2, TEXT, INK = P["bg"], P["card"], P["card2"], P["text"], P["ink"]
GOLD, BUY, SELL, INFO, WARN, VIOLET = P["gold"], P["buy"], P["sell"], P["info"], P["warn"], P["violet"]
UP, UP_FILL, DOWN, DOWN_FILL = P["up"], P["upf"], P["dn"], P["dnf"]
PANEL, ZONE = CARD, INFO                                   # names older files may import
LINE, LINE2, LINE3 = (_mix(CARD, P["hair"], t) for t in (0.085, 0.16, 0.30))   # hairline / stronger / strongest
GRIDC = _mix(CARD, P["hair"], 0.07)
MUTED, FAINT = _legible(P["muted"], CARD), _legible(P["faint"], CARD)
MUTED2, FAINT2 = _legible(P["muted"], CARD2), _legible(P["faint"], CARD2)
T_GOLD, T_BUY, T_SELL = (_legible(c, CARD) for c in (GOLD, BUY, SELL))
T_INFO, T_WARN, T_VIOLET = (_legible(c, CARD) for c in (INFO, WARN, VIOLET))
FOOT = _legible(P["faint"], BG)                           # footer text sits on the page, not on a card

# callers pass colours from msnr_config.COL (the old light palette): map them onto the dashboard tokens by meaning
_NAMES = {"buy": "buy", "sell": "sell", "gold": "gold", "info": "info", "warn": "warn", "violet": "violet",
          "text": "text", "muted": "muted", "zone": "info"}
_MAP = {}
for _n, _t in _NAMES.items():
    try:
        _MAP[str(K[_n]).lower()] = P[_t]
    except Exception:
        pass


def _tok(c, default=None):
    if not c:
        return default
    return _MAP.get(str(c).lower(), c)


def _on(col: str) -> str:
    """Readable text colour for a solid pill of colour `col` (dark ink, or white, whichever has more contrast)."""
    return INK if _contrast(col, INK) > _contrast(col, "#ffffff") else "#ffffff"


# type scale in design pixels (the canvas is 1200 wide; Discord shrinks it, so nothing visible is under 12 px)
FS_TITLE, FS_HERO, FS_VALUE, FS_PILL, FS_KICK, FS_BODY, FS_SMALL, FS_MICRO = 62, 118, 52, 24, 16, 16.5, 14, 12.5
# spacing: 4 pt base / 8 pt rhythm
W_DEFAULT, M, GAP, PAD, RAD = 1200, 32, 16, 24, 16
STORY_CLOSE = {1: 50, 2: 30, 3: 20}                         # % closed at TP1 / TP2 / TP3 (same numbers as the dashboard)

_CUR = {"USD": ("$", "#4CD98B", "#16804A"), "EUR": ("€", "#5C8DFF", "#1B3FBF"), "JPY": ("¥", "#FF6B8B", "#B3183F"),
        "GBP": ("£", "#B58CFF", "#5B2BB8")}
_LG = {"XAUUSD": [("Au", "#FFD76A", "#C98A12")], "XAGUSD": [("Ag", "#E5E7EB", "#7B8494")],
       "BTCUSD": [("B", "#FFB347", "#F7931A")], "ETHUSD": [("eth", "#8C9BFF", "#4B58C9")],
       "USOIL": [("oil", "#5B6475", "#171B26")], "TSLA": [("T", "#FF6B6B", "#B01E2E")],
       "GOOGL": [("G", "#6FA8FF", "#2F5FD0")]}


def _base_sym(s) -> str:
    return re.sub(r"(m|c|\.a)$", "", str(s or ""), flags=re.I).upper()


def _lw(px: float) -> float:
    """Line width: design pixels -> points (one design pixel is 0.72 pt on this canvas)."""
    return px * 0.72


# =======================================================================================
#  GEOMETRY
# =======================================================================================
def _rpath(x, y, w, h, r) -> MPath:
    """Rounded rectangle path.  r = one radius, or (top-left, top-right, bottom-right, bottom-left)."""
    rs = r if isinstance(r, (tuple, list)) else (r,) * 4
    m = min(w, h) / 2
    tl, tr, br, bl = [max(0.0, min(float(v), m)) for v in rs]
    k = 0.5523
    V, Cd = [], []

    def mv(a, b):
        V.append((a, b)); Cd.append(MPath.MOVETO)

    def ln(a, b):
        V.append((a, b)); Cd.append(MPath.LINETO)

    def cu(a, b, c_, d, e, f):
        V.extend([(a, b), (c_, d), (e, f)]); Cd.extend([MPath.CURVE4] * 3)

    mv(x + tl, y); ln(x + w - tr, y); cu(x + w - tr * (1 - k), y, x + w, y + tr * (1 - k), x + w, y + tr)
    ln(x + w, y + h - br); cu(x + w, y + h - br * (1 - k), x + w - br * (1 - k), y + h, x + w - br, y + h)
    ln(x + bl, y + h); cu(x + bl * (1 - k), y + h, x, y + h - bl * (1 - k), x, y + h - bl)
    ln(x, y + tl); cu(x, y + tl * (1 - k), x + tl * (1 - k), y, x + tl, y)
    V.append((x + tl, y)); Cd.append(MPath.CLOSEPOLY)
    return MPath(V, Cd)


def _niceStep(r: float) -> float:
    p = 10 ** math.floor(math.log10(max(r, 1e-12)))
    f = r / p
    return (1 if f < 1.5 else 2 if f < 3 else 5 if f < 7 else 10) * p


def _spread(ys: Sequence[float], gap: float, lo: float, hi: float, tie: Optional[Sequence[float]] = None) -> List[float]:
    """Move labels apart so none overlap, keeping them inside [lo, hi] and as close to where they belong as possible.
    `tie` breaks ties (labels clamped to the same edge keep their real order)."""
    if not ys:
        return []
    order = sorted(range(len(ys)), key=lambda i: (ys[i], tie[i] if tie is not None else 0))
    pos = [min(max(ys[i], lo), hi) for i in order]
    for k in range(1, len(pos)):
        pos[k] = max(pos[k], pos[k - 1] + gap)
    over = pos[-1] - hi
    if over > 0:
        pos = [p - over for p in pos]
        for k in range(len(pos) - 2, -1, -1):
            pos[k] = min(pos[k], pos[k + 1] - gap)
    out = [0.0] * len(ys)
    for j, i in enumerate(order):
        out[i] = pos[j]
    return out


_EM = {}


def _em_adv(path: str, ch: str) -> float:
    """Advance width of one character, in em (used for letter-spaced labels)."""
    key = (path, ch)
    if key not in _EM:
        try:
            f = fm.get_font(path)
            f.set_size(100, 72)
            _EM[key] = (f.load_char(ord(ch)).linearHoriAdvance / 65536.0 / 100.0) if f.get_char_index(ord(ch)) else 0.5
        except Exception:
            _EM[key] = 0.5
    return _EM[key]


# =======================================================================================
#  CANVAS   one top-down pixel grid for everything: cards, text, candles, tags
# =======================================================================================
class _Canvas:
    def __init__(self, w: int, h: int, dpi: int = 150):
        self.W, self.H = w, h
        self.fig = plt.figure(figsize=(w / 100, h / 100), dpi=dpi, facecolor=BG)
        self.cv = self.fig.add_axes([0, 0, 1, 1], zorder=0)
        self.cv.set_xlim(0, w)
        self.cv.set_ylim(h, 0)
        self.cv.axis("off")
        self._rend = self.fig.canvas.get_renderer()
        self._tw = {}

    def reset_view(self):
        self.cv.set_xlim(0, self.W)
        self.cv.set_ylim(self.H, 0)

    # ---- text -------------------------------------------------------------------
    @staticmethod
    def _fam(font):
        return DISP if font == "disp" else SANS

    def _px(self, size, font):
        return size * (DSC if font == "disp" else 1.0)

    def _base(self, y, px, va, font):
        cap = 0.70 if font == "disp" else 0.73
        return y + cap * px / 2 if va == "center" else y + cap * px if va == "top" else y

    def tw(self, s: str, size: float, font: str = "sans", weight: str = "normal", track: float = 0.0) -> float:
        """Text width in design pixels."""
        px, s = self._px(size, font), str(s)
        if track:
            path = fm.findfont(FontProperties(family=self._fam(font), weight=weight))
            return sum(_em_adv(path, c) * px for c in s) + track * px * max(0, len(s) - 1)
        key = (s, round(px, 2), font, weight)
        if key not in self._tw:
            t = self.cv.text(0, 0, s, fontsize=px * 0.72, fontfamily=self._fam(font), fontweight=weight, parse_math=False)
            self._tw[key] = t.get_window_extent(self._rend).width / self.fig.bbox.width * self.W
            t.remove()
        return self._tw[key]

    def text(self, x, y, s, size=FS_BODY, color=None, font="sans", weight="normal", ha="left", va="center",
             track=0.0, z=12, alpha=1.0):
        s, px = str(s), self._px(size, font)
        color = color or TEXT
        base = self._base(y, px, va, font)
        if not track:
            return self.cv.text(x, base, s, fontsize=px * 0.72, color=color, fontweight=weight, fontfamily=self._fam(font),
                                ha=ha, va="baseline", zorder=z, alpha=alpha, parse_math=False)
        path = fm.findfont(FontProperties(family=self._fam(font), weight=weight))
        adv = [_em_adv(path, c) * px for c in s]
        total = sum(adv) + track * px * max(0, len(s) - 1)
        cx = x - total if ha == "right" else x - total / 2 if ha == "center" else x
        for c, a in zip(s, adv):
            if c != " ":
                self.cv.text(cx, base, c, fontsize=px * 0.72, color=color, fontweight=weight, fontfamily=self._fam(font),
                             ha="left", va="baseline", zorder=z, alpha=alpha, parse_math=False)
            cx += a + track * px
        return None

    def label(self, x, y, s, color=None, size=FS_KICK, ha="left", z=12):
        """Small caps label (Bebas, letter-spaced) - the dashboard's .pl-k / .h4 style."""
        self.text(x, y, str(s).upper(), size=size, color=color or FAINT, font="disp", ha=ha, track=0.10, z=z)

    def fit(self, s: str, size: float, max_w: float, font="sans", weight="normal", track=0.0) -> str:
        s = str(s)
        if self.tw(s, size, font, weight, track) <= max_w:
            return s
        while len(s) > 1 and self.tw(s + "…", size, font, weight, track) > max_w:
            s = s[:-1]
        return s.rstrip() + "…"

    def wrap(self, s: str, size: float, max_w: float, max_lines: int, weight="normal") -> List[str]:
        words, lines, cur = _clean(s).split(" "), [], ""
        for wd in words:
            trial = (cur + " " + wd).strip()
            if cur and self.tw(trial, size, "sans", weight) > max_w:
                lines.append(cur)
                cur = wd
            else:
                cur = trial
        if cur:
            lines.append(cur)
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            last = lines[-1]
            while last and self.tw(last + "…", size, "sans", weight) > max_w:
                last = last[:-1]
            lines[-1] = last.rstrip() + "…"
        return lines

    # ---- shapes -----------------------------------------------------------------
    def rr(self, x, y, w, h, fc=CARD, ec=LINE, r=RAD, lw=1.0, z=1, alpha=1.0, ls="-"):
        p = PathPatch(_rpath(x, y, w, h, r), fc=fc, ec=ec, lw=_lw(lw) if ec != "none" else 0, zorder=z, alpha=alpha, ls=ls)
        self.cv.add_patch(p)
        return p

    def card(self, x, y, w, h, fc=CARD, ec=LINE, r=RAD, lw=1.0, z=1, lamp=0.0):
        """Dashboard card: carbon plate, hairline, a 1 px highlight on the top edge; lamp>0 adds the gold glow."""
        p = self.rr(x, y, w, h, fc=fc, ec=ec, r=r, lw=lw, z=z)
        if DARK:
            self.line(x + r, y + 0.8, x + w - r, y + 0.8, col=P["hair"], lw=1.0, z=z + 0.05, alpha=0.07)
        if lamp:
            self.lamp(x, y, w, h, p, lamp, z=z + 0.02)
        return p

    def lamp(self, x, y, w, h, clip_patch, strength=0.16, color=None, z=1.5):
        """The gold lamp: radial glow from the top-left corner (dashboard .board background)."""
        nx, ny = max(8, int(w / 5)), max(8, int(h / 5))
        gx, gy = np.meshgrid((np.arange(nx) + .5) / nx * w, (np.arange(ny) + .5) / ny * h)
        d = np.sqrt(((gx + 0.04 * w) / (0.85 * w)) ** 2 + ((gy + 0.10 * h) / (2.4 * h)) ** 2)
        arr = np.zeros((ny, nx, 4))
        arr[..., :3] = to_rgb(color or GOLD)
        arr[..., 3] = np.clip(1 - d / 0.72, 0, 1) * strength
        im = self.cv.imshow(arr, extent=(x, x + w, y + h, y), origin="upper", aspect="auto", interpolation="bilinear", zorder=z)
        im.set_clip_path(clip_patch)
        self.reset_view()

    def line(self, x0, y0, x1, y1, col=LINE, lw=1.0, z=2, ls="-", alpha=1.0, cap="butt"):
        self.cv.plot([x0, x1], [y0, y1], color=col, lw=_lw(lw), zorder=z, ls=ls, alpha=alpha, solid_capstyle=cap, dash_capstyle="butt")

    def tri(self, cx, cy, s, up=True, col=None, z=12):
        """Solid triangle (the dashboard's ▲ / ▼, drawn so it never depends on a font)."""
        a, b = (s * 0.80, -s * 0.90) if up else (-s * 0.80, s * 0.90)
        self.cv.add_patch(Polygon([(cx - s, cy + a), (cx + s, cy + a), (cx, cy + b)], closed=True, fc=col or TEXT, ec="none", zorder=z))

    def diamond(self, cx, cy, s, col=None, z=12):
        self.cv.add_patch(Polygon([(cx, cy - s), (cx + s, cy), (cx, cy + s), (cx - s, cy)], closed=True, fc=col or TEXT, ec="none", zorder=z))

    def dot(self, cx, cy, r, fc, ec="none", lw=1.0, z=12):
        self.cv.add_patch(Circle((cx, cy), r, fc=fc, ec=ec, lw=_lw(lw) if ec != "none" else 0, zorder=z))

    def hexmark(self, cx, cy, r=9, z=12):
        """The dashboard's favicon: a gold hexagon with a mint lamp in the middle."""
        pts = [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in range(-90, 270, 60)]
        self.cv.add_patch(Polygon(pts, closed=True, fc="none", ec=GOLD, lw=_lw(1.8), zorder=z, joinstyle="round"))
        self.dot(cx, cy, r * 0.30, BUY, z=z)

    # ---- components -------------------------------------------------------------
    def logo(self, x, yc, sym, d=46, z=12) -> float:
        """Currency / asset badges, the same as the dashboard's logo().  Returns the width used."""
        b = _base_sym(sym)
        spec = _LG.get(b)
        if not spec and re.fullmatch(r"[A-Z]{6}", b):
            spec = [_CUR.get(c, (c[0], "#9B6BFF", "#5B2BB8")) for c in (b[:3], b[3:])]
        if not spec:
            spec = [((b[:1] or "?"), "#9B6BFF", "#5B2BB8")]
        step = d * 0.62
        for k, (g, a, bcol) in enumerate(spec):
            cx = x + d / 2 + k * step
            self.dot(cx, yc, d / 2 + (2 if k else 0), CARD if DARK else CARD, z=z + k * 0.2 - 0.1)       # ring that separates two badges
            self.dot(cx, yc, d / 2 - 0.5, bcol, z=z + k * 0.2)
            self.dot(cx - d * 0.05, yc - d * 0.06, d / 2 - 3.5, _mix(a, bcol, 0.25), z=z + k * 0.2 + 0.05)
            ink = _on(_mix(a, bcol, 0.4))
            if g == "eth":
                self.diamond(cx, yc, d * 0.22, ink, z=z + k * 0.2 + 0.1)
            elif g == "oil":
                self.dot(cx, yc + d * 0.05, d * 0.17, "#ffffff", z=z + k * 0.2 + 0.1)
                self.cv.add_patch(Polygon([(cx - d * 0.15, yc), (cx + d * 0.15, yc), (cx, yc - d * 0.26)], closed=True, fc="#ffffff", ec="none", zorder=z + k * 0.2 + 0.1))
            else:
                self.text(cx, yc, g, size=d * (0.40 if len(g) > 1 else 0.46), color=ink, weight="bold", ha="center", z=z + k * 0.2 + 0.1)
        return d + step * (len(spec) - 1)

    def pill(self, x, yc, s, col, size=FS_PILL, filled=True, h=34, align="left", pad=16, icon=None, z=12) -> Tuple[float, float]:
        """Rounded label.  icon = 'up' | 'down' | 'diamond' | None.  Returns (x_left, x_right)."""
        tw = self.tw(s, size, "disp", track=0.08)
        iw = (size * 0.62 + 9) if icon else 0
        w = tw + iw + 2 * pad
        x0 = x if align == "left" else x - w
        if filled:
            fc, ec, tc = col, "none", _on(col)
        else:
            fc, ec, tc = _mix(CARD, col, 0.14), _mix(CARD, col, 0.40), _legible(col, CARD)
        self.rr(x0, yc - h / 2, w, h, fc=fc, ec=ec, r=h / 2, lw=1.1, z=z)
        cx = x0 + pad
        if icon:
            s_ = size * 0.30
            if icon == "diamond":
                self.diamond(cx + s_, yc, s_ * 1.1, tc, z=z + 1)
            else:
                self.tri(cx + s_, yc, s_, up=icon == "up", col=tc, z=z + 1)
            cx += iw
        self.text(cx, yc, s, size=size, color=tc, font="disp", track=0.08, z=z + 1)
        return x0, x0 + w

    def tag(self, x, yc, label, value, col, solid=True, h=27, size=15.5, arrow=0, z=14) -> float:
        """Price tag for the ladder:  [ LABEL | 1.29442 ].  Label cell is the colour, number cell is plain.  Returns the width."""
        wl = self.tw(label, size, "disp", track=0.07) + 20
        wv = self.tw(value, size + 2.5, "disp", track=0.03) + 18 + (12 if arrow else 0)
        self.rr(x, yc - h / 2, wl + wv, h, fc=CARD2, ec=col if solid else _mix(CARD2, col, 0.6), r=7, lw=1.2, z=z)
        lc, tc = (col, _on(col)) if solid else (_mix(CARD2, col, 0.20), _legible(col, _mix(CARD2, col, 0.20)))
        self.rr(x, yc - h / 2, wl, h, fc=lc, ec="none", r=(7, 0, 0, 7), z=z + 0.2)
        self.text(x + 10, yc, label, size=size, color=tc, font="disp", track=0.07, z=z + 0.4)
        self.text(x + wl + 9, yc, value, size=size + 2.5, color=TEXT, font="disp", track=0.03, z=z + 0.4)
        if arrow:
            self.tri(x + wl + wv - 11, yc, 3.6, up=arrow > 0, col=col, z=z + 0.4)
        return wl + wv

    def tile(self, x, y, w, h, label, value, vcol, caption=None, bar=None, ends=None, icon=None, vsize=FS_VALUE, caption2=None):
        """Stat tile: small caps label, one big figure, then a caption or a progress bar (dashboard .pl-tile)."""
        self.card(x, y, w, h)
        self.label(x + 22, y + 27, label)
        size = vsize
        while size > 22 and self.tw(str(value), size, "disp", track=0.03) > w - 44 - (24 if icon else 0):
            size -= 2
        vx = x + 22
        if icon:
            self.tri(vx + 9, y + 66, 9, up=icon == "up", col=vcol)
            vx += 26
        self.text(vx, y + 68, str(value), size=size, color=vcol, font="disp", track=0.03)
        if bar is not None:
            frac, tcol = bar
            bx, bw, by = x + 22, w - 44, y + h - (40 if ends else 22)
            self.rr(bx, by - 3.5, bw, 7, fc=LINE2, ec="none", r=3.5, z=3)
            if frac > 0:
                self.rr(bx, by - 3.5, max(7.0, bw * frac), 7, fc=tcol, ec="none", r=3.5, z=4)
            if ends:
                self.text(bx, y + h - 17, ends[0], size=FS_SMALL - 1, color=FAINT, weight="medium")
                self.text(bx + bw, y + h - 17, ends[1], size=FS_SMALL - 1, color=FAINT, weight="medium", ha="right")
        elif caption:
            yc = y + h - (41 if caption2 else 21)
            self.text(x + 22, yc, self.fit(caption, FS_SMALL, w - 44, weight="medium"), size=FS_SMALL, color=MUTED, weight="medium")
            if caption2:
                self.text(x + 22, yc + 21, self.fit(caption2, FS_SMALL - 1, w - 44, weight="medium"), size=FS_SMALL - 1, color=FAINT, weight="medium")

    def header(self, title, sub, sym=None, y=M, h=118, max_title=520):
        """Glance layer: lamp-lit card, badge, big Bebas name, one quiet line under it.  Returns (card_y, card_h)."""
        self.card(M, y, self.W - 2 * M, h, lamp=0.17)
        x = M + 28
        if sym:
            x += self.logo(x, y + h / 2 - 2, sym, d=50) + 18
        self.text(x, y + 49, self.fit(title, FS_TITLE, max_title, "disp", track=0.04), size=FS_TITLE, font="disp", track=0.04)
        self.text(x, y + 94, sub, size=FS_BODY - 1, color=MUTED, weight="medium")
        return y, h

    def footer(self, left: str, right: str = ""):
        self.hexmark(M + 12, self.H - 25, 8)
        self.text(M + 30, self.H - 25, left, size=FS_MICRO + 0.5, color=FOOT, weight="medium")
        if right:
            self.text(self.W - M - 4, self.H - 25, right, size=FS_MICRO + 0.5, color=FOOT, weight="medium", ha="right")

    def save(self, path) -> str:
        self.fig.savefig(path, facecolor=BG)
        plt.close(self.fig)
        return str(path)


# =======================================================================================
#  CHART HELPERS   (pixel mapping, candles, grid, ladder, labels)
# =======================================================================================
class _Plot:
    """Maps (candle index, price) to canvas pixels.  The x range is -1 .. right, like the old matplotlib axes."""

    def __init__(self, x, y, w, h, right, ymin, ymax):
        self.x, self.y, self.w, self.h, self.right, self.ymin, self.ymax = x, y, w, h, right, ymin, ymax

    def X(self, i):
        return self.x + (np.asarray(i, dtype=float) + 1) / (self.right + 1) * self.w

    def Y(self, v):
        return self.y + (1 - (np.asarray(v, dtype=float) - self.ymin) / (self.ymax - self.ymin)) * self.h

    @property
    def step(self):
        return self.w / (self.right + 1)

    def ins(self, v):
        return self.ymin <= v <= self.ymax

    def cl(self, v):
        return min(max(v, self.ymin), self.ymax)

    def arrow(self, v):
        return 0 if self.ins(v) else (1 if v > self.ymax else -1)


def _clean_words(s, n=60) -> str:
    return level_phrase(_clean(s), notes=True)[:n]


def _grid(cv: _Canvas, pl: _Plot, dg: int):
    """Quiet grid, price scale on the left, one stronger line at the bottom."""
    step = _niceStep((pl.ymax - pl.ymin) / 5)
    v = math.ceil(pl.ymin / step) * step
    while v <= pl.ymax:
        y = float(pl.Y(v))
        cv.line(pl.x, y, pl.x + pl.w, y, col=GRIDC, lw=1.0, z=2)
        d = dg if abs(v) < 1000 else max(0, dg - 1) if dg > 2 else dg
        cv.text(pl.x - 12, y, fmt(v, d), size=FS_MICRO, color=FAINT, weight="medium", ha="right")
        v += step
    cv.line(pl.x, pl.y + pl.h, pl.x + pl.w, pl.y + pl.h, col=LINE2, lw=1.0, z=2)


def _stamp(ts: float, sec: int) -> str:
    d = ts_to_utc(ts)
    return d.strftime("%d %b ’%y") if sec and sec >= 86400 else d.strftime("%d %b %H:%M")


def _time_axis(cv: _Canvas, pl: _Plot, t, sec: int):
    n = len(t)
    for frac in (0.06, 0.28, 0.5, 0.72, 0.94):
        i = int(frac * (n - 1))
        try:
            x = float(pl.X(i))
            cv.line(x, pl.y + pl.h, x, pl.y + pl.h + 5, col=LINE2, lw=1.0, z=2)
            cv.text(x, pl.y + pl.h + 21, _stamp(t[i], sec), size=FS_MICRO, color=FAINT, weight="medium", ha="center")
        except Exception:
            pass
    cv.text(pl.x + pl.w, pl.y + pl.h + 21, "UTC", size=FS_MICRO, color=MUTED, weight="bold", ha="right")


def _candles(cv: _Canvas, pl: _Plot, o, h, l, c, live: bool = False):
    """Quiet candles: pale body + outline of the same hue, wick in the outline colour.  Mint = up, warm grey = down."""
    n = len(o)
    x = pl.X(np.arange(n))
    up = c >= o
    wick_c = [UP if u else DOWN for u in up]
    segs = [[(x[i], float(pl.Y(h[i]))), (x[i], float(pl.Y(l[i])))] for i in range(n)]
    cv.cv.add_collection(LineCollection(segs, colors=wick_c, linewidths=_lw(1.15), zorder=4, alpha=0.95))
    bw = max(2.4, pl.step * 0.64)
    ytop, ybot = pl.Y(np.maximum(o, c)), pl.Y(np.minimum(o, c))
    polys = []
    for i in range(n):
        yt, yb = float(ytop[i]), float(ybot[i])
        if yb - yt < 1.6:
            yt, yb = (yt + yb) / 2 - 0.8, (yt + yb) / 2 + 0.8
        polys.append([(x[i] - bw / 2, yt), (x[i] + bw / 2, yt), (x[i] + bw / 2, yb), (x[i] - bw / 2, yb)])
    cv.cv.add_collection(PolyCollection(polys, facecolors=[UP_FILL if u else DOWN_FILL for u in up], edgecolors=wick_c,
                                        linewidths=_lw(1.1), zorder=4.2))
    if live:                                              # the forming candle gets a dashed outline
        (x0, yt), (x1, _), _, (_, yb) = polys[-1]
        cv.cv.add_patch(Rectangle((x0 - 2.5, yt - 2.5), x1 - x0 + 5, yb - yt + 5, fill=False, ec=TEXT, lw=_lw(1.1),
                                  ls=(0, (3, 2.5)), zorder=5, alpha=0.9))


class _Rail:
    """The price ladder: tags on the right edge of a chart.  Spread so they never overlap; leader line when one moved."""

    def __init__(self):
        self.items = []

    def add(self, y, label, value, col, solid=True, arrow=0, true=None):
        self.items.append(dict(y=float(y), label=label, value=value, col=col, solid=solid, arrow=arrow, true=float(y if true is None else true)))

    def width(self, cv: _Canvas, size=15.5) -> float:
        return max((cv.tw(it["label"], size, "disp", track=0.07) + 20 + cv.tw(it["value"], size + 2.5, "disp", track=0.03) + 18 + (12 if it["arrow"] else 0)
                    for it in self.items), default=0.0)

    def draw(self, cv: _Canvas, pl: _Plot):
        if not self.items:
            return
        ys = _spread([float(pl.Y(it["y"])) for it in self.items], 33, pl.y + 14, pl.y + pl.h - 14,
                     tie=[-it.get("true", it["y"]) for it in self.items])
        x = pl.x + pl.w + 16
        for it, yy in zip(self.items, ys):
            y_true = float(pl.Y(it["y"]))
            if abs(yy - y_true) > 3:
                cv.line(pl.x + pl.w, y_true, x, yy, col=it["col"], lw=1.1, alpha=0.75, z=13)
            cv.tag(x, yy, it["label"], it["value"], it["col"], solid=it["solid"], arrow=it["arrow"])


def _plates(cv: _Canvas, pl: _Plot, items, right_edge: Optional[float] = None):
    """Small words that sit on the chart, on a soft plate so they stay readable over candles.
    items = [(price, text, colour)].  They are spread apart so no two overlap."""
    if not items:
        return
    sz, hh = FS_SMALL - 0.5, 22
    ys = _spread([float(pl.Y(p)) - 15 for p, _, _ in items], hh + 3, pl.y + 12, pl.y + pl.h - 12)
    for (p, txt, col), yy in zip(items, ys):
        txt = cv.fit(txt, sz, pl.w * 0.46, weight="semibold")
        w = cv.tw(txt, sz, weight="semibold") + 16
        x = (right_edge - w) if right_edge is not None else pl.x + 10
        cv.rr(x, yy - hh / 2, w, hh, fc=CARD, ec=_mix(CARD, col, 0.28), r=6, lw=1.0, z=9, alpha=0.93)
        cv.text(x + 8, yy, txt, size=sz, color=_legible(col, CARD), weight="semibold", z=10)


def _qm_points(cv: _Canvas, pl: _Plot, pts, idx_of):
    """The QM pattern: gold dots joined by a thin gold thread, labelled L / H / LL / HH."""
    xs = []
    for p in pts:
        i = idx_of(p["t"])
        xs.append(float(pl.X(i)))
    if len(pts) >= 2:
        cv.cv.plot(xs, [float(pl.Y(p["price"])) for p in pts], color=GOLD, lw=_lw(1.4), alpha=0.65, zorder=5)
    for p, x in zip(pts, xs):
        y = float(pl.Y(p["price"]))
        top = p.get("top", p["label"] in ("H", "HH"))
        cv.dot(x, y, 4.6, GOLD, ec=CARD, lw=1.4, z=6)
        cv.text(x, y + (-16 if top else 18), p["label"], size=17, color=T_GOLD, font="disp", ha="center", track=0.05, z=7)


# =======================================================================================
#  1. SIGNAL
# =======================================================================================
def render_signal(sig, path) -> str:
    ch = sig.chart
    if not ch or not ch.get("t"):
        return ""
    d, dg = sig.direction, sig.digits
    side_col = BUY if d > 0 else SELL
    t = np.array(ch["t"], dtype=float)
    o, h, l, c = (np.array(ch[k], dtype=float) for k in ("o", "h", "l", "c"))
    n = len(t)
    sec = int(ch.get("sec") or 0)
    sym = getattr(sig, "symbol", "") or sig.name

    W = W_DEFAULT
    hy, hh = M, 118
    ty, th = hy + hh + GAP, 142
    cy, chh = ty + th + GAP, 480
    dy, dh = cy + chh + GAP, 196
    H = dy + dh + 56
    cv = _Canvas(W, H)

    # ---------------- glance: header ----------------
    x = W - M - 28
    pill_x0, _ = cv.pill(x, hy + hh / 2, str(sig.side).upper(), side_col, size=34, h=60, pad=26, icon="up" if d > 0 else "down", align="right")
    x = pill_x0 - 20
    blocks = getattr(sig, "blocks", None) or [("RATING", f"{sig.rating:.1f}", 150, "/10"), ("GRADE", str(sig.grade), 84, "")]
    for lab, val, bw, suffix in blocks:
        x -= bw + 16
        cv.line(x + bw + 10, hy + 26, x + bw + 10, hy + hh - 26, col=LINE2, lw=1.0)
        cv.label(x, hy + 32, lab)
        cv.text(x, hy + 71, val, size=50, color=T_GOLD, font="disp", track=0.03)
        if suffix:
            cv.text(x + cv.tw(val, 50, "disp", track=0.03) + 6, hy + 78, suffix, size=FS_SMALL, color=FAINT, weight="medium")
            for s_ in range(10):                                                     # ten-segment meter
                cv.rr(x + s_ * 14.5, hy + 94, 11, 5, fc=GOLD if (s_ + 1) <= round(sig.rating) else LINE2, ec="none", r=2.5, z=4)
        x -= 8
    sub = f"{_clean(sig.setup)}  ·  {ch['tf']} chart" + (f"  ·  {sig.id}" if getattr(sig, "id", "") else "")
    cv.header(sig.name, sub, sym=sym, y=hy, h=hh, max_title=max(220, x - 200))

    # ---------------- glance: the trade ladder, as numbers ----------------
    z_lo, z_hi = ch["zone"]
    zone_h = max(z_hi - z_lo, (h.max() - l.min()) * 0.004)
    pips = getattr(sig, "sl_pips", None)
    basis = list(getattr(sig, "tp_basis", []) or [])
    tiles = [("ENTRY", fmt(sig.entry, dg), TEXT, "Entry zone" if z_hi > z_lo else "Entry price",
              f"{fmt(z_lo, dg)} – {fmt(z_hi, dg)}" if z_hi > z_lo else None, None),
             ("STOP LOSS", fmt(sig.sl, dg), T_SELL, "−1R  ·  stop out", f"{pips:g} pips from entry" if pips else None, "down" if d > 0 else "up")]
    for i, (p, rr) in enumerate(zip(sig.tps, sig.rrs)):
        why = _cap(str(basis[i])) if i < len(basis) and basis[i] and not str(basis[i]).endswith("R") else None
        close = f"  ·  close {STORY_CLOSE[i + 1]}%" if (i + 1) in STORY_CLOSE and getattr(sig, "show_close", True) else ""
        tiles.append((f"TARGET {i + 1}", fmt(p, dg), T_BUY, f"{_signed(rr)}R{close}", why, "up" if d > 0 else "down"))
    tw_ = (W - 2 * M - GAP * (len(tiles) - 1)) / len(tiles)
    for k, (lab, val, col, cap, cap2, icon) in enumerate(tiles):
        cv.tile(M + k * (tw_ + GAP), ty, tw_, th, lab, val, col, caption=cap, caption2=cap2, icon=icon, vsize=50)

    # ---------------- scan: the chart ----------------
    cx, cw = M, W - 2 * M
    cv.card(cx, cy, cw, chh)
    lo_v, hi_v = float(l.min()), float(h.max())
    lo_v, hi_v = (min(lo_v, sig.sl), max(hi_v, sig.tps[0])) if d > 0 else (min(lo_v, sig.tps[0]), max(hi_v, sig.sl))
    pad = (hi_v - lo_v) * 0.08
    ymin, ymax = lo_v - pad, hi_v + pad
    right = n + 14

    rail = _Rail()
    for ln in ch.get("lines", []):
        if ln.get("kind") != "tl" and ln.get("style") == "origin" and ymin <= ln["price"] <= ymax:
            rail.add(ln["price"], "START", fmt(ln["price"], dg), GOLD, solid=False)
    probe = _Plot(0, 0, 1, 1, right, ymin, ymax)
    rail.add(sig.entry, "ENTRY", fmt(sig.entry, dg), TEXT)
    rail.add(probe.cl(sig.sl), "STOP −1R", fmt(sig.sl, dg), SELL, arrow=probe.arrow(sig.sl), true=sig.sl)
    for i, (p, rr) in enumerate(zip(sig.tps, sig.rrs)):
        rail.add(probe.cl(p), f"TP{i + 1} {_signed(rr)}R", fmt(p, dg), BUY, arrow=probe.arrow(p), true=p)
    plot_x, plot_y = cx + 96, cy + 24
    plot_w = (cx + cw - 20) - rail.width(cv) - 16 - plot_x
    pl = _Plot(plot_x, plot_y, plot_w, chh - 24 - 52, right, ymin, ymax)

    _grid(cv, pl, dg)
    X, Y = pl.X, pl.Y
    zx0, zx1 = float(X(0)), float(X(right))
    cv.rr(zx0, float(Y(z_lo + zone_h)), zx1 - zx0, float(Y(z_lo) - Y(z_lo + zone_h)), fc=INFO, ec="none", r=0, z=2.2, alpha=0.14)
    for yy in (z_lo, z_lo + zone_h):
        cv.line(zx0, float(Y(yy)), zx1, float(Y(yy)), col=INFO, lw=1.0, alpha=0.55, z=2.4)
    _candles(cv, pl, o, h, l, c)

    def idx_of(ts):
        return int(np.clip(np.searchsorted(t, ts), 0, n - 1))

    left_plates = [(z_lo + zone_h, "Entry zone" if z_hi > z_lo else "Entry", INFO)]
    right_plates = []
    for ln in ch.get("lines", []):                                         # origin / shoulder / trendline
        if ln.get("kind") == "tl":
            ys = ln["p1"] + ln["slope"] * (t - ln["t1"])
            px_, py_ = X(np.arange(n)), Y(ys)
            ok = (ys >= ymin) & (ys <= ymax)
            if ok.sum() > 1:
                cv.cv.plot(px_[ok], py_[ok], color=VIOLET, lw=_lw(1.7), ls=(0, (5, 3)), zorder=5, alpha=0.95)
                right_plates.append((float(ys[ok][-1]), _clean(ln["label"])[:40], VIOLET))
        else:
            origin = ln.get("style") == "origin"
            colr = GOLD if origin else FAINT
            if pl.ins(ln["price"]):
                cv.line(zx0, float(Y(ln["price"])), zx1, float(Y(ln["price"])), col=colr, lw=1.9 if origin else 1.1, ls="-" if origin else (0, (1.5, 3)), z=5)
                left_plates.append((ln["price"], ("Start · " if origin else "") + _clean_words(ln["label"], 44), colr))

    pts = sorted(ch.get("points", []), key=lambda p: p["t"])
    if pts:
        _qm_points(cv, pl, pts, idx_of)

    # position box: risk below / above entry, reward towards TP1
    bx0 = max(0, n - 18)
    bxp = float(X(bx0))
    cv.rr(bxp, float(min(Y(sig.entry), Y(sig.sl))), zx1 - bxp, abs(float(Y(sig.entry) - Y(sig.sl))), fc=SELL, ec="none", r=0, z=2.3, alpha=0.15)
    tp1y = pl.cl(sig.tps[0])
    cv.rr(bxp, float(min(Y(sig.entry), Y(tp1y))), zx1 - bxp, abs(float(Y(tp1y) - Y(sig.entry))), fc=BUY, ec="none", r=0, z=2.3, alpha=0.14)
    cv.line(zx0, float(Y(sig.entry)), zx1, float(Y(sig.entry)), col=TEXT, lw=1.0, alpha=0.30, z=3)
    cv.line(bxp, float(Y(sig.entry)), zx1, float(Y(sig.entry)), col=TEXT, lw=2.0, z=5)
    cv.line(zx0, float(Y(pl.cl(sig.sl))), zx1, float(Y(pl.cl(sig.sl))), col=SELL, lw=1.0, alpha=0.28, z=3)
    cv.line(bxp, float(Y(pl.cl(sig.sl))), zx1, float(Y(pl.cl(sig.sl))), col=SELL, lw=2.0, z=5, alpha=1 if pl.ins(sig.sl) else 0.5)
    for p in sig.tps:
        yy = float(Y(pl.cl(p)))
        cv.line(zx0, yy, zx1, yy, col=BUY, lw=1.0, alpha=0.24, z=3)
        cv.line(bxp, yy, zx1, yy, col=BUY, lw=2.0, ls=(0, (5, 3)), z=5, alpha=1 if pl.ins(p) else 0.5)
    def _zone_word(yy, txt, col):
        w_ = cv.tw(txt, 16, "disp", track=0.08) + 18
        cv.rr(zx1 - w_ - 10, yy - 12, w_, 24, fc=CARD, ec=_mix(CARD, col, 0.35), r=7, lw=1.0, z=9, alpha=0.94)
        cv.text(zx1 - w_ - 1, yy, txt, size=16, color=_legible(col, CARD), font="disp", track=0.08, z=10)

    _zone_word(float(Y((sig.entry + sig.sl) / 2)), "RISK  1R", SELL)
    if pl.ins(sig.tps[0]):
        _zone_word(float(Y((sig.entry + sig.tps[0]) / 2)), f"REWARD  {sig.rrs[0]:.1f}R", BUY)

    for b in ch.get("badges", []):                                         # lower-timeframe confirmations
        if pl.ins(b["price"]):
            bxx, byy = float(X(n - 2)), float(Y(b["price"]))
            cv.tri(bxx, byy, 5.5, up=d > 0, col=VIOLET, z=7)
            right_plates.append((b["price"], f"{b.get('label', '')} · {b.get('tf', '')}", VIOLET))

    _plates(cv, pl, left_plates)
    _plates(cv, pl, right_plates, right_edge=bxp - 12)
    rail.draw(cv, pl)
    _time_axis(cv, pl, t, sec)

    # ---------------- detail: why + context ----------------
    cv.card(M, dy, W - 2 * M, dh)
    cv.label(M + 28, dy + 34, getattr(sig, "why_title", "Why this trade"))
    why = _clean(getattr(sig, "why", "")) or "The setup passed every check in the plan."
    for k, ln in enumerate(cv.wrap(why, FS_BODY + 1, 500, 5)):
        cv.text(M + 28, dy + 70 + k * 27, ln, size=FS_BODY + 1, color=TEXT)
    smt = _clean(getattr(sig, "smt", "")).split(" ")[0].title() if getattr(sig, "smt", "") else ""
    origin_txt = level_phrase(sig.origin_desc, notes=False) if getattr(sig, "origin_desc", "") else (
        f"{getattr(sig, 'origin_tf', '')} · {str(getattr(sig, 'origin_state', '')).title()}" if getattr(sig, "origin_tf", "") else "")
    story = f"{sig.storyline} · step {getattr(sig, 'phase', '')} of 3" if getattr(sig, "storyline", "") else ""
    kv = getattr(sig, "facts", None) or [(lab, str(val)) for lab, val in (("SESSION", getattr(sig, "session", "")), ("90-MINUTE CYCLE", getattr(sig, "qt", "")),
                                         ("SMT", smt), ("STORYLINE", story), ("STARTED AT", origin_txt),
                                         ("ENTRY TRIGGER", getattr(sig, "entry_badge", ""))) if val]
    kx, colw = M + 590, 252
    cv.line(kx - 28, dy + 26, kx - 28, dy + dh - 26, col=LINE2, lw=1.0)
    for k, (lab, val) in enumerate(kv[:6]):
        xx, yy = kx + (k % 2) * (colw + 16), dy + 36 + (k // 2) * 58
        cv.label(xx, yy, lab, size=FS_KICK - 1)
        cv.text(xx, yy + 25, cv.fit(val, FS_BODY - 1, colw - 6, weight="semibold"), size=FS_BODY - 1, color=TEXT, weight="semibold")

    cv.footer(BRAND, "R = one unit of risk, the distance from entry to stop  ·  times are UTC")
    return cv.save(path)


# =======================================================================================
#  2. STORYLINE MAP
# =======================================================================================
def _sym_of(card: dict) -> str:
    for k in ("symbol", "base"):
        if card.get(k):
            return str(card[k])
    tail = str(card.get("subtitle", "")).split("·")[-1].strip()
    return tail if re.fullmatch(r"[A-Za-z0-9.]{3,12}", tail) else str(card.get("name", ""))


def _away(price: float, target: float) -> str:
    pct = abs(target - price) / price * 100.0 if price else 0.0
    return "right at it" if pct < 0.05 else f"{pct:.1f}% away"


def _lower1(s: str) -> str:
    return s[:1].lower() + s[1:]


def render_map(card: dict, path) -> str:
    """Draw one storyline (or the 'no storyline yet' view).  Returns the file path, or '' if there is nothing to draw."""
    if not card or not card.get("t"):
        return ""
    dg = int(card.get("digits", 2))
    t = np.array(card["t"], dtype=float)
    o, h, l, c = (np.array(card[k], dtype=float) for k in ("o", "h", "l", "c"))
    n = min(len(t), len(o), len(h), len(l), len(c))
    if n < 2:
        return ""
    t, o, h, l, c = t[:n], o[:n], h[:n], l[:n], c[:n]
    sec = int(card.get("sec") or 0)
    state = card.get("state", "WAIT")
    up = state == "UP"
    scol = BUY if up else SELL if state == "DOWN" else WARN
    price = float(card.get("price") or c[-1])
    origin, dest = card.get("origin"), card.get("dest")
    phase = int(card.get("phase") or 0)
    prog = card.get("progress")
    W = W_DEFAULT

    # ---------------- words for the story (measured first, so the card is exactly tall enough) ----------------
    note = _clean(card.get("note", ""))
    chips = [(tx, _tok(co)) for tx, co in card.get("chips", [])]
    badge_txt = _clean(card.get("badge", "")).lower()
    chips = [(_clean(tx), co) for tx, co in chips if _clean(tx).lower() != badge_txt][:5]
    nodes = []
    if state in ("UP", "DOWN") and origin:
        o_words = level_phrase(origin.get("words", ""), notes=False) or "its start level"
        started = note if note.startswith("Price ") else (
            f"Price {'bounced from' if up else 'was pushed down from'} the {_lower1(o_words)} at {fmt(origin['price'], dg)}, "
            f"then a candle body broke the structure.")
        pr = None if prog is None else min(max(float(prog) / 100.0 if float(prog) > 1.0 else float(prog), 0.0), 1.0)
        step = STEP_NAME.get(phase, "The move is running")
        now = (f"{step} (step {phase} of 3). Price {fmt(price, dg)} is {pr * 100:.0f}% of the way." if pr is not None
               else f"{step} (step {phase} of 3). Price is {fmt(price, dg)}.")
        if dest:
            going = f"Next stop: the {_lower1(level_phrase(dest.get('words', ''), notes=False) or 'target')} at {fmt(dest['price'], dg)}, {_away(price, float(dest['price']))}."
        else:
            going = "Open space. There is no big level in front of price."
        nodes = [("Where it started", started, False), ("Where it is now", now, True), ("Where it is going", going, False)]
        nodes = [tuple(x) for x in card.get("nodes") or nodes]              # a caller may bring its own three steps
    meas = _Canvas(W, 200)
    node_lines = [meas.wrap(tx, FS_BODY, 548, 3) for _, tx, _ in nodes]
    wait_lines = meas.wrap(note or "No storyline is running right now. The map switches on the moment price rejects a fresh "
                           "level and a candle body breaks the structure.", FS_BODY + 1, 548, 5) if not nodes else []
    extra_note = [] if (not nodes or note.startswith("Price ") or not note) else meas.wrap(note, FS_SMALL + 0.5, 420, 4)
    plt.close(meas.fig)
    thread_h = sum(24 + len(ls) * 24 + 22 for ls in node_lines) if nodes else 26 + len(wait_lines) * 27
    if nodes:
        legend = [("gold", "Start: the level the move left"), ("target", "Target: the next big level price is heading for")]
        if card.get("apex") is not None:
            legend.append(("head", "QM head: a close beyond it cancels the story"))
        legend += [("dots", "Gold dots: the QM pattern (L, H, LL, HH)"), ("forming", "Dashed outline: the candle is still forming")]
        legend = [tuple(x) for x in card.get("legend") or legend]
    else:
        legend = []
        if card.get("zones"):
            legend.append(("zones", "Green and red bands: trade zones still ahead"))
        if card.get("levels") or card.get("lines"):
            legend.append(("dotted", "Dotted lines: nearby support and resistance"))
        legend.append(("forming", "Dashed outline: the candle is still forming"))
    legend_n = len(legend)
    right_h = 36 + (44 if chips else 0) + legend_n * 30 + (len(extra_note) * 21 + 12 if extra_note else 0)
    stats = list(card.get("stats", []))[:4]

    hy, hh = M, 118
    ty, th = hy + hh + GAP, 142
    cy = ty + th + GAP if stats else hy + hh + GAP
    chh = 476
    dy = cy + chh + GAP
    dh = max(thread_h, right_h) + 78
    H = dy + dh + 56
    cv = _Canvas(W, H)

    # ---------------- glance: header ----------------
    word = {"UP": "GOING UP", "DOWN": "GOING DOWN"}.get(state, "WAITING")
    ptxt = _clean(card.get("pill", "")).upper() or word
    ptxt = re.sub(r"^[▲▼◆]\s*", "", ptxt)
    x0, _ = cv.pill(W - M - 28, hy + hh / 2, ptxt, scol, size=34, h=60, pad=26, icon="up" if up else "down" if state == "DOWN" else "diamond", align="right")
    xr = x0 - 14
    if card.get("badge"):
        bx0, _ = cv.pill(xr, hy + hh / 2, _clean(card["badge"]).upper(), _tok(card.get("badge_col")) or GOLD, size=18, filled=False, h=38, align="right", pad=16)
        xr = bx0 - 14
    cv.header(card.get("name", ""), _clean(card.get("subtitle", "")), sym=_sym_of(card), y=hy, h=hh, max_title=max(220, xr - 200))

    # ---------------- glance: stat tiles ----------------
    if stats:
        tw_ = (W - 2 * M - GAP * (len(stats) - 1)) / len(stats)
        for k, (lab, val, col) in enumerate(stats):
            x = M + k * (tw_ + GAP)
            tcol = _legible(_tok(col, TEXT) or TEXT, CARD)
            LAB = lab.upper()
            if isinstance(val, (tuple, list)):                              # (progress, step) -> % + bar
                p_, _s = val
                frac = min(max(float(p_) / 100.0 if float(p_) > 1.0 else float(p_), 0.0), 1.0)
                ends = (f"START  {fmt(origin['price'], dg)}", f"{card.get('dest_label', 'TARGET')}  {fmt(dest['price'], dg)}") if origin and dest else None
                cv.tile(x, ty, tw_, th, "PROGRESS", f"{frac * 100:.0f}%", T_GOLD, bar=(frac, GOLD), ends=ends)
                continue
            cap = cap2 = None
            if LAB.startswith(("TARGET", "NEXT")) and dest:
                dd = abs(float(dest["price"]) - price)
                cap, cap2 = _away(price, float(dest["price"])), f"{fmt(dd, dg)} to go"
            elif LAB.startswith("PRICE") and origin:
                dd = price - float(origin["price"])
                cap = f"{fmt(abs(dd), dg)} {'above' if dd >= 0 else 'below'} the start"
            elif LAB.startswith("STEP"):
                cap = STEP_NAME.get(phase)
            elif LAB.startswith("CHECK"):
                cap = "checks agree"
            cv.tile(x, ty, tw_, th, lab, val, tcol, caption=cap, caption2=cap2)

    # ---------------- scan: the map ----------------
    cx, cw = M, W - 2 * M
    cv.card(cx, cy, cw, chh)
    right = n + 12
    lo_c, hi_c = min(float(l.min()), price), max(float(h.max()), price)
    span = max(hi_c - lo_c, abs(price) * 0.002)
    ymin, ymax = lo_c, hi_c
    wants = []
    if origin:
        wants.append((float(origin.get("lo", origin["price"])), float(origin.get("hi", origin["price"]))))
    if dest:
        wants.append((float(dest["price"]), float(dest["price"])))
    wants += [(float(z["lo"]), float(z["hi"])) for z in card.get("zones", [])]
    wants += [(float(ln["price"]), float(ln["price"])) for ln in card.get("lines", [])]
    if card.get("fib"):
        wants.append((float(card["fib"]["lo"]), float(card["fib"]["hi"])))
    for a, b in wants:                                                      # stretch the view only for things that are close
        if a >= lo_c - 0.9 * span and b <= hi_c + 0.9 * span:
            ymin, ymax = min(ymin, a), max(ymax, b)
    pad = (ymax - ymin) * 0.08
    ymin, ymax = ymin - pad, ymax + pad
    probe = _Plot(0, 0, 1, 1, right, ymin, ymax)
    minh = (ymax - ymin) * 0.004

    rail, plates = _Rail(), []
    dcol = (SELL if dest.get("role") == "R" else BUY) if dest else GOLD
    if origin:
        rail.add(probe.cl(float(origin["price"])), "START", fmt(origin["price"], dg), GOLD, arrow=probe.arrow(float(origin["price"])), true=float(origin["price"]))
    apex = card.get("apex")
    near_start = origin is not None and apex is not None and abs(float(apex) - float(origin["price"])) < (ymax - ymin) * 0.02
    show_apex = apex is not None and probe.ins(float(apex)) and not near_start
    if show_apex:
        rail.add(float(apex), "QM HEAD", fmt(apex, dg), GOLD, solid=False)
    if dest:
        dp = float(dest["price"])
        rail.add(probe.cl(dp), card.get("dest_label", "TARGET"), fmt(dp, dg), dcol, arrow=probe.arrow(dp), true=dp)
    rail.add(price, "NOW", fmt(price, dg), TEXT)
    zones = [z for z in card.get("zones", []) if not (float(z["hi"]) < ymin or float(z["lo"]) > ymax)]
    for z in zones:
        zc = BUY if z.get("side") == "BUY" else SELL
        rail.add((float(z["lo"]) + float(z["hi"])) / 2, f"{z.get('side', '')} ZONE", fmt((float(z["lo"]) + float(z["hi"])) / 2, dg), zc, solid=False)
    fb = card.get("fib")
    fib_in = fb and not (float(fb["hi"]) < ymin or float(fb["lo"]) > ymax)
    if fib_in:
        rail.add((float(fb["lo"]) + float(fb["hi"])) / 2, "FIB", re.sub(r"(?i)\bfib\b", "", _clean(fb.get("label", ""))).strip().replace(" – ", "–")[:14] or "zone", VIOLET, solid=False)
    levels = [lv for lv in card.get("levels", []) if probe.ins(float(lv["price"]))]
    for lv in levels:
        lc = SELL if lv.get("role") == "R" else BUY
        rail.add(float(lv["price"]), "RESISTANCE" if lv.get("role") == "R" else "SUPPORT", fmt(lv["price"], dg), lc, solid=False)
    xlines = [ln for ln in card.get("lines", []) if probe.ins(float(ln["price"]))]
    for ln in xlines:
        rail.add(float(ln["price"]), _clean(ln.get("label", "")).upper()[:14], fmt(ln["price"], dg), _tok(ln.get("col"), FAINT), solid=False)

    plot_x, plot_y = cx + 96, cy + 24
    plot_w = (cx + cw - 20) - rail.width(cv) - 16 - plot_x
    pl = _Plot(plot_x, plot_y, plot_w, chh - 24 - 52, right, ymin, ymax)
    X, Y = pl.X, pl.Y
    zx0, zx1 = float(X(0)), float(X(right))

    _grid(cv, pl, dg)
    if origin and float(origin.get("hi", 0)) > float(origin.get("lo", 0)):                        # the start level is a zone, not a line
        ohi, olo = min(float(origin["hi"]), ymax), max(float(origin["lo"]), ymin)
        if ohi > olo:
            cv.rr(zx0, float(Y(ohi)), zx1 - zx0, float(Y(olo) - Y(ohi)), fc=GOLD, ec="none", r=0, z=2.2, alpha=0.13)
    for z in zones:
        zc = BUY if z.get("side") == "BUY" else SELL
        zl, zh = float(z["lo"]), max(float(z["hi"]), float(z["lo"]) + minh)
        cv.rr(zx0, float(Y(min(zh, ymax))), zx1 - zx0, float(Y(max(zl, ymin)) - Y(min(zh, ymax))), fc=zc, ec="none", r=0, z=2.2, alpha=0.15)
        for yy in (zl, zh):
            if probe.ins(yy):
                cv.line(zx0, float(Y(yy)), zx1, float(Y(yy)), col=zc, lw=1.0, alpha=0.5, z=2.4)
        plates.append((min(zh, ymax), f"{_cap(str(z.get('side', '')).lower())} zone · {_clean(z.get('label', ''))[:22]}", zc))
    if fib_in:
        fl, fh = float(fb["lo"]), max(float(fb["hi"]), float(fb["lo"]) + minh)
        cv.rr(zx0, float(Y(min(fh, ymax))), zx1 - zx0, float(Y(max(fl, ymin)) - Y(min(fh, ymax))), fc=VIOLET, ec="none", r=0, z=2.2, alpha=0.17)
        plates.append((min(fh, ymax), "Fibonacci zone", VIOLET))
    _candles(cv, pl, o, h, l, c, live=True)
    for lv in levels:
        lc = SELL if lv.get("role") == "R" else BUY
        cv.line(zx0, float(Y(lv["price"])), zx1, float(Y(lv["price"])), col=lc, lw=1.1, ls=(0, (1.5, 3)), alpha=0.85, z=3)
        if lv.get("words"):
            plates.append((float(lv["price"]), level_phrase(lv["words"], notes=False), lc))
    for ln in xlines:
        cv.line(zx0, float(Y(ln["price"])), zx1, float(Y(ln["price"])), col=_tok(ln.get("col"), FAINT), lw=1.1, ls=(0, (6, 3, 1.5, 3)), alpha=0.8, z=3)

    # the gold thread: START ───── NOW ────► TARGET
    if origin:
        op = float(origin["price"])
        if pl.ins(op):
            cv.line(zx0, float(Y(op)), zx1, float(Y(op)), col=GOLD, lw=2.0, z=5)
            plates.append((op, "Start · " + level_phrase(origin.get("words", "")), GOLD))
    if show_apex:
        cv.line(zx0, float(Y(float(apex))), zx1, float(Y(float(apex))), col=GOLD, lw=1.2, ls=(0, (5, 4)), alpha=0.6, z=3)
        plates.append((float(apex), "QM head · a close beyond it cancels the story", GOLD))
    if dest:
        dp = float(dest["price"])
        if pl.ins(dp):
            cv.line(zx0, float(Y(dp)), zx1, float(Y(dp)), col=dcol, lw=2.0, ls=(0, (6, 4)), z=5)
            plates.append((dp, card.get("dest_label", "TARGET").capitalize() + " · " + (level_phrase(dest.get("words", ""), notes=False) or "next level"), dcol))
        cv.cv.annotate("", xy=(float(X(n + 8)), float(Y(pl.cl(dp)))), xytext=(float(X(n - 1)), float(Y(price))), zorder=6,
                       arrowprops=dict(arrowstyle="-|>", color=GOLD, lw=_lw(2.0), ls=(0, (4, 3)), alpha=0.95, shrinkA=2, shrinkB=0, mutation_scale=14))

    pts = sorted(card.get("points", []), key=lambda p: p["t"])
    if pts:
        _qm_points(cv, pl, pts, lambda ts: int(np.clip(np.searchsorted(t, ts), 0, n - 1)))
    cv.line(float(X(max(0, n - 12))), float(Y(price)), zx1, float(Y(price)), col=TEXT, lw=1.6, z=5)

    if origin and dest and float(dest["price"]) != float(origin["price"]):         # the journey ruler: START ▸ NOW ▸ TARGET
        op_, dp_ = float(origin["price"]), float(dest["price"])
        xk = pl.x + pl.w * 0.972
        a, b, nw = float(Y(pl.cl(op_))), float(Y(pl.cl(dp_))), float(Y(pl.cl(price)))
        cv.rr(xk, min(a, b), 6, abs(a - b), fc=CARD, ec=_mix(CARD, GOLD, 0.5), r=3, lw=1.0, z=8)
        cv.rr(xk, min(a, nw), 6, abs(nw - a), fc=GOLD, ec="none", r=3, z=9, alpha=0.9)
        if prog is not None:                                                        # the engine's own number wins, so tile, ruler and text agree
            pct = min(max(float(prog) / 100.0 if float(prog) > 1.0 else float(prog), 0.0), 1.0) * 100
        else:
            pct = min(max((price - op_) / (dp_ - op_), 0.0), 1.0) * 100
        lab = f"{pct:.0f}%"
        lw_ = cv.tw(lab, 19, "disp", track=0.04) + 16
        cv.rr(xk - 12 - lw_ + 6, nw - 13, lw_, 26, fc=CARD, ec=_mix(CARD, GOLD, 0.5), r=7, lw=1.0, z=9)
        cv.text(xk - 12 - lw_ + 14, nw, lab, size=19, color=T_GOLD, font="disp", track=0.04, z=10)

    _plates(cv, pl, plates)
    rail.draw(cv, pl)
    _time_axis(cv, pl, t, sec)

    # ---------------- detail: the story, in three steps + how to read the map ----------------
    cv.card(M, dy, W - 2 * M, dh)
    lx = M + 30
    if nodes:
        cv.label(lx, dy + 34, "The story, in three steps")
        y = dy + 74
        for (kick, _tx, is_now), ls in zip(nodes, node_lines):
            ring_y = y - 2
            cv.dot(lx + 6, ring_y, 6.5, GOLD if is_now else CARD, ec=GOLD, lw=2.2, z=14)
            if is_now:
                cv.dot(lx + 6, ring_y, 11, GOLD, z=13, ec="none")
                cv.cv.patches[-1].set_alpha(0.22)
            if kick != nodes[-1][0]:                                         # thread down to the next step
                cv.line(lx + 6, ring_y + 12, lx + 6, y + 22 + len(ls) * 24 - 2, col=LINE2, lw=1.3, z=12)
            cv.label(lx + 32, y - 2, kick, color=FAINT)
            for k, ln in enumerate(ls):
                cv.text(lx + 32, y + 24 + k * 24, ln, size=FS_BODY, color=TEXT)
            y += 24 + len(ls) * 24 + 22
    else:
        cv.label(lx, dy + 34, "No storyline yet")
        for k, ln in enumerate(wait_lines):
            cv.text(lx, dy + 74 + k * 27, ln, size=FS_BODY + 1, color=TEXT)

    kx = M + 640
    cv.line(kx - 28, dy + 26, kx - 28, dy + dh - 26, col=LINE2, lw=1.0)
    y = dy + 34
    if chips:
        cv.label(kx, y, "Tags")
        xc, yc_ = kx, y + 32
        for txt, col in chips:
            wtxt = cv.tw(txt.upper(), 17, "disp", track=0.08) + 32
            if xc + wtxt > M + W - 2 * M - 28:
                xc, yc_ = kx, yc_ + 40
            _, xe = cv.pill(xc, yc_, txt.upper(), col or GOLD, size=17, filled=False, h=30, pad=14)
            xc = xe + 8
        y = yc_ + 40
    else:
        y += 0
    cv.label(kx, y, "How to read this map")
    ly = y + 30
    for kind, txt in legend:
        if kind == "gold":
            cv.line(kx, ly, kx + 26, ly, col=GOLD, lw=2.2)
        elif kind == "target":
            cv.line(kx, ly, kx + 26, ly, col=dcol, lw=2.2, ls=(0, (4, 3)))
        elif kind == "head":
            cv.line(kx, ly, kx + 26, ly, col=GOLD, lw=1.4, ls=(0, (4, 3)), alpha=0.7)
        elif kind == "dots":
            cv.line(kx + 3, ly, kx + 23, ly, col=GOLD, lw=1.2, alpha=0.65)
            cv.dot(kx + 3, ly, 4, GOLD, ec=CARD, z=13)
            cv.dot(kx + 23, ly, 4, GOLD, ec=CARD, z=13)
        elif kind == "zones":
            cv.rr(kx, ly - 8, 12, 16, fc=BUY, ec="none", r=2, alpha=0.55, z=13)
            cv.rr(kx + 14, ly - 8, 12, 16, fc=SELL, ec="none", r=2, alpha=0.55, z=13)
        elif kind == "dotted":
            cv.line(kx, ly, kx + 26, ly, col=FAINT, lw=1.6, ls=(0, (1.5, 3)))
        else:
            cv.cv.add_patch(Rectangle((kx + 6, ly - 8), 14, 16, fill=False, ec=TEXT, lw=_lw(1.2), ls=(0, (3, 2.5)), zorder=13))
        cv.text(kx + 40, ly, txt, size=FS_SMALL + 0.5, color=MUTED, weight="medium")
        ly += 30
    if extra_note:
        for k, ln in enumerate(extra_note):
            cv.text(kx, ly + 10 + k * 21, ln, size=FS_SMALL + 0.5, color=MUTED)

    cv.footer(BRAND, "Times are UTC  ·  a storyline is context, never an order")
    return cv.save(path)


# =======================================================================================
#  3. REPORT CHART
# =======================================================================================
def render_equity(rows, title: str, path, subtitle: str = "") -> str:
    """rows = [(label, r_value)] in time order.  Cumulative R (gold line) with a bar for every result."""
    W = W_DEFAULT
    r = np.array([x[1] for x in rows], dtype=float) if rows else np.array([])
    cum = np.cumsum(r) if len(r) else r
    nT = len(r)
    hy, hh = M, 118
    ty, th = hy + hh + GAP, 214
    cy, chh = ty + th + GAP, 410
    H = cy + chh + 56
    cv = _Canvas(W, H)

    sub = subtitle or "Gold line = running total in R  ·  bars = each closed signal"
    cv.header(title, sub, y=hy, h=hh, max_title=W - 2 * M - 440)
    cv.pill(W - M - 28, hy + hh / 2, f"{nT} CLOSED SIGNAL{'S' if nT != 1 else ''}", GOLD, size=22, filled=False, h=44, align="right", pad=20)

    # ---------------- glance: the one big number, then the rest on the same ruler ----------------
    total = float(cum[-1]) if nT else 0.0
    hcol = T_BUY if total > 0 else T_SELL if total < 0 else MUTED
    hx, hw = M, 410
    cv.card(hx, ty, hw, th, lamp=0.15)
    cv.label(hx + 28, ty + 34, "Total result")
    sign = "up" if total > 0 else "down" if total < 0 else None
    vx = hx + 28
    if sign:
        cv.tri(vx + 15, ty + 104, 15, up=sign == "up", col=hcol)
        vx += 44
    vtxt = f"{_signed(total)}R" if nT else "0.0R"
    cv.text(vx, ty + 108, vtxt, size=FS_HERO if cv.tw(vtxt, FS_HERO, "disp", track=0.02) < hw - 56 - (44 if sign else 0) else 92, color=hcol, font="disp", track=0.02)
    cv.text(hx + 28, ty + th - 34, "all closed signals" if nT else "nothing closed yet", size=FS_SMALL + 1, color=MUTED, weight="medium")

    if nT:
        peak = np.maximum.accumulate(np.r_[0.0, cum])[1:]
        dd = float((peak - cum).max())
        wins, loss = int((r > 0.05).sum()), int((r < -0.05).sum())
        avg = total / nT
        mini = [("TRADES", f"{nT}", TEXT, f"{wins} won  ·  {loss} lost  ·  {nT - wins - loss} even"),
                ("WIN RATE", f"{wins / nT * 100:.0f}%", T_GOLD, "results above +0.05R"),
                ("AVERAGE", f"{_signed(avg)}R", T_BUY if avg > 0 else T_SELL if avg < 0 else MUTED, "per closed signal"),
                ("BEST", f"{_signed(float(r.max()))}R", T_BUY, "single result"),
                ("WORST", f"{_signed(float(r.min()))}R", T_SELL, "single result"),
                ("MAX DRAWDOWN", f"−{dd:.1f}R", T_WARN, "peak to trough")]
    else:
        mini = [("TRADES", "0", TEXT, "in this period"), ("WIN RATE", "–", MUTED, "nothing to measure yet"),
                ("MAX DRAWDOWN", "–", MUTED, "nothing to measure yet")]
    gx0 = hx + hw + GAP
    cols = 3
    tw_ = (W - M - gx0 - GAP * (cols - 1)) / cols
    nrows = 1 if len(mini) <= cols else 2
    thh = (th - GAP * (nrows - 1)) / nrows
    for k, (lab, val, col, cap) in enumerate(mini):
        x, y = gx0 + (k % cols) * (tw_ + GAP), ty + (k // cols) * (thh + GAP)
        if nrows == 1:
            cv.tile(x, y, tw_, thh, lab, val, col, caption=cap)
            continue
        cv.card(x, y, tw_, thh)                                                       # compact tile
        cv.label(x + 20, y + 24, lab, size=FS_KICK - 1)
        cv.text(x + 20, y + 54, val, size=40, color=col, font="disp", track=0.03)
        cv.text(x + 20, y + thh - 15, cv.fit(cap, FS_SMALL - 1, tw_ - 40, weight="medium"), size=FS_SMALL - 1, color=MUTED, weight="medium")

    # ---------------- scan: the curve ----------------
    cx, cw = M, W - 2 * M
    cv.card(cx, cy, cw, chh)
    px0, py0 = cx + 92, cy + 30
    pw, ph = cw - 92 - 150, chh - 30 - 60
    if nT:
        lo = min(float(cum.min()), float(r.min()), 0.0)
        hi = max(float(cum.max()), float(r.max()), 0.0)
        span = max(hi - lo, 2.0)
        lo, hi = lo - span * 0.10, hi + span * 0.14
        step = max(1.0, float(round(_niceStep((hi - lo) / 5))))
        Yr = lambda v: py0 + (1 - (np.asarray(v, dtype=float) - lo) / (hi - lo)) * ph
        stp = pw / (nT + 0.2)
        Xr = lambda i: px0 + (np.asarray(i, dtype=float) + 0.6) * stp
        y0 = float(Yr(0.0))
        v = math.ceil(lo / step) * step
        while v <= hi:                                                                # whole-R rules
            yy = float(Yr(v))
            zero = abs(v) < 1e-9
            cv.line(px0, yy, px0 + pw, yy, col=LINE3 if zero else GRIDC, lw=1.6 if zero else 1.0, z=2.5 if zero else 2)
            cv.text(px0 - 14, yy, "0" if zero else f"{_signed(v, 0)}R", size=FS_MICRO, color=MUTED if zero else FAINT, weight="semibold" if zero else "medium", ha="right")
            v += step
        xs, ys = Xr(np.arange(nT)), Yr(cum)
        bw = max(2.0, stp * 0.62)
        polys, cols_ = [], []
        for i in range(nT):
            a, b = y0, float(Yr(r[i]))
            polys.append([(xs[i] - bw / 2, min(a, b)), (xs[i] + bw / 2, min(a, b)), (xs[i] + bw / 2, max(a, b)), (xs[i] - bw / 2, max(a, b))])
            cols_.append(BUY if r[i] > 0.05 else SELL if r[i] < -0.05 else FAINT)
        cv.cv.add_collection(PolyCollection(polys, facecolors=cols_, edgecolors="none", alpha=0.5, zorder=3))
        lx = np.r_[px0, xs]
        ly = np.r_[y0, ys]
        cv.cv.fill_between(lx, y0, ly, where=ly <= y0, color=BUY, alpha=0.12, interpolate=True, lw=0, zorder=2.6)
        cv.cv.fill_between(lx, y0, ly, where=ly >= y0, color=SELL, alpha=0.14, interpolate=True, lw=0, zorder=2.6)
        cv.cv.plot(lx, ly, color=GOLD, lw=_lw(3.0), zorder=6, solid_capstyle="round", solid_joinstyle="round")
        cv.dot(float(xs[-1]), float(ys[-1]), 6.5, GOLD, ec=CARD, lw=2.4, z=7)
        hi_i = int(np.argmax(cum))
        if nT > 3 and cum[hi_i] > 0 and hi_i != nT - 1:
            cv.dot(float(xs[hi_i]), float(ys[hi_i]), 5.5, CARD, ec=GOLD, lw=2.0, z=7)
            lab = f"Peak {_signed(float(cum[hi_i]))}R"
            w_ = cv.tw(lab, FS_SMALL, weight="semibold") + 16
            cv.rr(float(xs[hi_i]) - w_ / 2, float(ys[hi_i]) - 40, w_, 24, fc=CARD, ec=_mix(CARD, GOLD, 0.4), r=7, lw=1.0, z=8)
            cv.text(float(xs[hi_i]), float(ys[hi_i]) - 28, lab, size=FS_SMALL, color=T_GOLD, weight="semibold", ha="center", z=9)
        cv.tag(px0 + pw + 18, min(max(float(ys[-1]), py0 + 14), py0 + ph - 14), "TOTAL", f"{_signed(total)}R", GOLD)
        yb = py0 + ph
        cv.line(px0, yb, px0 + pw, yb, col=LINE2, lw=1.0, z=2)
        for i in sorted({0, nT // 2, nT - 1}):
            lab = str(rows[i][0])[:12] if rows[i][0] not in (None, "") else f"#{i + 1}"
            cv.text(float(xs[i]), yb + 22, lab, size=FS_MICRO, color=FAINT, weight="medium", ha="center")
    else:                                                                              # empty state, with a voice
        yb = py0 + ph
        cv.line(px0, yb, px0 + pw, yb, col=LINE2, lw=1.0, z=2)
        cv.line(px0 + 40, py0 + ph / 2, px0 + pw - 40, py0 + ph / 2, col=GOLD, lw=1.8, ls=(0, (5, 5)), alpha=0.55)
        cv.text(px0 + pw / 2, py0 + ph / 2 - 44, "NOTHING HAS CLOSED YET", size=52, font="disp", ha="center", track=0.05)
        cv.text(px0 + pw / 2, py0 + ph / 2 + 44, "The gold line starts the moment the first signal finishes.", size=FS_BODY + 1, color=MUTED, ha="center")

    cv.footer(BRAND, "R = one unit of risk, the distance from entry to stop")
    return cv.save(path)
