"""User-made screens: the layout format, shared by the web UI (editor, saving) and
lcd_screen.py (drawing on the LCD).

A screen is JSON, never code:
  {"name": "My screen", "bg": "#0b0d12", "widgets": [{"type": "text", "x": 10, ...}, ...]}
Widgets are drawn in list order (later ones on top). sanitize() is the only way a
layout gets saved or drawn: unknown keys are dropped, values are clamped to range.
"""
import os
import re

WIDTH, HEIGHT = 480, 320
MAX_WIDGETS = 80
MAX_SCREENS = 100
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
COLOR_RE = re.compile(r"^#[0-9a-f]{6}$")

# Font faces offered in the editor: first file that exists wins. The web UI serves
# the same file to the browser, so the editor measures text exactly like the LCD.
_ROBOTO = ("/usr/share/fonts/truetype/roboto/", "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/",
           "/usr/share/fonts/truetype/roboto/hinted/")
_DEJAVU = "/usr/share/fonts/truetype/dejavu/"
FONTS = {
    "sans":  [d + "Roboto-Bold.ttf" for d in _ROBOTO] + [_DEJAVU + "DejaVuSans-Bold.ttf"],
    "plain": [d + "Roboto-Regular.ttf" for d in _ROBOTO] + [_DEJAVU + "DejaVuSans.ttf"],
    "light": [d + "Roboto-Light.ttf" for d in _ROBOTO] + [_DEJAVU + "DejaVuSans-ExtraLight.ttf",
                                                          _DEJAVU + "DejaVuSans.ttf"],
    "condensed": [d + "RobotoCondensed-Bold.ttf" for d in _ROBOTO]
                 + [_DEJAVU + "DejaVuSansCondensed-Bold.ttf", _DEJAVU + "DejaVuSans-Bold.ttf"],
    "serif": [_DEJAVU + "DejaVuSerif-Bold.ttf", _DEJAVU + "DejaVuSerif.ttf"],
    "mono":  [_DEJAVU + "DejaVuSansMono-Bold.ttf", _DEJAVU + "DejaVuSansMono.ttf"],
}


def font_file(face):
    for path in FONTS.get(face, FONTS["sans"]):
        if os.path.isfile(path):
            return path
    return None


# Values a text widget can show as {key}: key -> (label in the editor, sample text)
METRICS = {
    "time":         ("Time", "19:28"),
    "date":         ("Date", "Tue 24 Nov"),
    "day":          ("Day of the week", "Tuesday"),
    "host":         ("Hostname", "pihole"),
    "ip":           ("IP address", "192.168.1.53"),
    "queries":      ("Queries today", "29,681"),
    "blocked":      ("Blocked today", "7,196"),
    "allowed":      ("Allowed today", "22,485"),
    "blocked_pct":  ("Blocked %", "24.2%"),
    "allowed_pct":  ("Allowed %", "75.8%"),
    "clients":      ("Clients today", "14"),
    "queries_hour": ("Queries this hour", "1,204"),
    "last_blocked": ("Last blocked domain", "ads.doubleclick.net"),
    "cpu":          ("CPU", "23%"),
    "mem":          ("Memory", "38%"),
    "disk":         ("Disk", "41%"),
    "temp":         ("Temperature", "52°C"),
    "uptime":       ("Uptime", "12d 7h"),
    "load":         ("Load average", "0.42"),
}

# Values a bar or ring can show: key -> (label, sample 0..100). Temperature is
# shown on a 0-85 °C scale.
PERCENTS = {
    "blocked_pct": ("Blocked %", 24.2),
    "allowed_pct": ("Allowed %", 75.8),
    "cpu":         ("CPU", 23.0),
    "mem":         ("Memory", 38.0),
    "disk":        ("Disk", 41.0),
    "temp":        ("Temperature (0–85 °C)", 61.6),
}

# What a 24-hour line chart can plot
SERIES = {
    "total":   "All queries",
    "blocked": "Blocked queries",
    "allowed": "Allowed queries",
    "pct":     "Blocked %",
}

# What a list widget can show: key -> label
SOURCES = {
    "last_blocked": "Latest blocked domains",
    "top_blocked":  "Top blocked domains today",
    "top_domains":  "Top domains today",
    "top_clients":  "Top clients today",
}

# Sample data so the editor shows something realistic
SAMPLE_HOURLY = [(310, 60), (200, 41), (160, 35), (150, 30), (170, 39), (380, 90), (820, 190),
                 (1300, 320), (1500, 360), (1400, 330), (1300, 310), (1400, 345), (1500, 370),
                 (1380, 330), (1300, 300), (1400, 350), (1600, 390), (1800, 440), (1900, 470),
                 (1880, 455), (1760, 430), (1500, 360), (1000, 240), (560, 130)]
SAMPLE_LISTS = {
    "last_blocked": [("ads.doubleclick.net", None), ("telemetry.microsoft.com", None),
                     ("graph.facebook.com", None), ("app-measurement.com", None),
                     ("analytics.tiktok.com", None), ("pixel.adsafeprotected.com", None),
                     ("ads.yahoo.com", None), ("securepubads.g.doubleclick.net", None)],
    "top_blocked":  [("ads.doubleclick.net", 1032), ("telemetry.microsoft.com", 977),
                     ("graph.facebook.com", 905), ("app-measurement.com", 880),
                     ("securepubads.g.doubleclick.net", 860), ("analytics.tiktok.com", 812),
                     ("pixel.adsafeprotected.com", 790), ("ads.yahoo.com", 744)],
    "top_domains":  [("www.google.com", 3902), ("api.github.com", 3511), ("i.ytimg.com", 3120),
                     ("www.youtube.com", 2804), ("connectivity-check.ubuntu.com", 2410),
                     ("time.apple.com", 2066), ("netflix.com", 1750), ("spotify.com", 1422)],
    "top_clients":  [("living-room-tv", 8810), ("macbook-pro", 6420), ("iphone", 4770),
                     ("nas", 3520), ("work-laptop", 2660), ("ipad", 2030),
                     ("echo-kitchen", 1460), ("printer", 1170)],
}

# Widget types: property -> spec. Specs:
#   ("int", default, min, max)  ("color", default)  ("str", default, maxlen)
#   ("enum", default, choices)  ("bool", default)
_FACES = tuple(FONTS)
TYPES = {
    "rect": {
        "color": ("color", "#1f2430"), "radius": ("int", 8, 0, 160),
        "outline": ("color", "#2a3040"), "outline_w": ("int", 0, 0, 20),
    },
    "text": {
        "text": ("str", "Text", 200), "font": ("enum", "sans", _FACES),
        "size": ("int", 20, 6, 160), "color": ("color", "#e6e8ec"),
        "align": ("enum", "left", ("left", "center", "right")),
    },
    "bar": {
        "metric": ("enum", "blocked_pct", tuple(PERCENTS)), "color": ("color", "#ef5350"),
        "track": ("color", "#2a3040"), "radius": ("int", 4, 0, 80),
    },
    "ring": {
        "metric": ("enum", "blocked_pct", tuple(PERCENTS)), "color": ("color", "#ef5350"),
        "track": ("color", "#2a3040"), "thickness": ("int", 12, 1, 80),
        "show_value": ("bool", True), "text_color": ("color", "#e6e8ec"),
    },
    "chart": {
        "color": ("color", "#42a5f5"), "color2": ("color", "#ef5350"),
    },
    "list": {
        "source": ("enum", "last_blocked", tuple(SOURCES)), "font": ("enum", "sans", _FACES),
        "size": ("int", 14, 6, 60), "color": ("color", "#e6e8ec"), "color2": ("color", "#8a93a3"),
        "numbered": ("bool", False),
    },
    "line": {
        "direction": ("enum", "horizontal", ("horizontal", "vertical", "down", "up")),
        "color": ("color", "#2a3040"), "thickness": ("int", 2, 1, 40), "dash": ("int", 0, 0, 40),
    },
    "ellipse": {
        "color": ("color", "#1f2430"), "filled": ("bool", True),
        "outline": ("color", "#42a5f5"), "outline_w": ("int", 0, 0, 40),
    },
    "gauge": {
        "metric": ("enum", "cpu", tuple(PERCENTS)), "style": ("enum", "half", ("half", "wide")),
        "color": ("color", "#42a5f5"), "track": ("color", "#2a3040"),
        "thickness": ("int", 14, 1, 80), "show_value": ("bool", True),
        "text_color": ("color", "#e6e8ec"),
    },
    "meter": {
        "metric": ("enum", "cpu", tuple(PERCENTS)), "segments": ("int", 16, 2, 60),
        "gap": ("int", 3, 0, 20), "vertical": ("bool", False),
        "color": ("color", "#66bb6a"), "color2": ("color", "#ef5350"),
        "hot_at": ("int", 75, 0, 100), "track": ("color", "#2a3040"),
    },
    "spark": {
        "series": ("enum", "total", tuple(SERIES)), "color": ("color", "#42a5f5"),
        "thickness": ("int", 2, 1, 12), "filled": ("bool", True), "fill": ("color", "#16283d"),
    },
    "clock": {
        "face": ("color", "#171b23"), "ticks": ("color", "#8a93a3"),
        "hands": ("color", "#e6e8ec"), "accent": ("color", "#ef5350"),
    },
}
GEOMETRY = {"x": ("int", 0, -WIDTH, 2 * WIDTH), "y": ("int", 0, -HEIGHT, 2 * HEIGHT),
            "w": ("int", 100, 1, 2 * WIDTH), "h": ("int", 40, 1, 2 * HEIGHT)}
DEFAULT_SIZE = {"rect": (160, 90), "text": (200, 30), "bar": (200, 14), "ring": (100, 100),
                "chart": (300, 90), "list": (240, 120), "line": (200, 8), "ellipse": (100, 100),
                "gauge": (160, 90), "meter": (200, 20), "spark": (300, 80), "clock": (120, 120)}

STARTER = {
    "name": "Overview", "bg": "#0b0d12",
    "widgets": [
        {"type": "text", "x": 14, "y": 10, "w": 250, "h": 26, "text": "{host}", "size": 22},
        {"type": "text", "x": 266, "y": 14, "w": 200, "h": 20, "text": "{date}  {time}",
         "size": 15, "color": "#8a93a3", "align": "right"},
        {"type": "rect", "x": 10, "y": 46, "w": 225, "h": 110, "color": "#171b23"},
        {"type": "text", "x": 24, "y": 56, "w": 200, "h": 14, "text": "BLOCKED TODAY",
         "size": 11, "color": "#8a93a3"},
        {"type": "text", "x": 24, "y": 74, "w": 200, "h": 50, "text": "{blocked_pct}",
         "size": 44, "color": "#ef5350"},
        {"type": "bar", "x": 24, "y": 132, "w": 197, "h": 10},
        {"type": "rect", "x": 245, "y": 46, "w": 225, "h": 110, "color": "#171b23"},
        {"type": "ring", "x": 255, "y": 56, "w": 90, "h": 90, "metric": "cpu",
         "color": "#42a5f5", "thickness": 10},
        {"type": "text", "x": 355, "y": 66, "w": 110, "h": 16, "text": "{queries} queries",
         "size": 13},
        {"type": "text", "x": 355, "y": 88, "w": 110, "h": 16, "text": "{clients} clients",
         "size": 13},
        {"type": "text", "x": 355, "y": 110, "w": 110, "h": 16, "text": "{temp}", "size": 13,
         "color": "#66bb6a"},
        {"type": "rect", "x": 10, "y": 166, "w": 460, "h": 144, "color": "#171b23"},
        {"type": "text", "x": 24, "y": 176, "w": 300, "h": 14, "text": "QUERIES · LAST 24 HOURS",
         "size": 11, "color": "#8a93a3"},
        {"type": "chart", "x": 24, "y": 198, "w": 432, "h": 98},
    ],
}



def _t(kind, x, y, w, h, **props):
    return {"type": kind, "x": x, "y": y, "w": w, "h": h, **props}


DIM, PANEL, LINE = "#8a93a3", "#171b23", "#2a3040"
RED, BLUE, GREEN, AMBER, PURPLE = "#ef5350", "#42a5f5", "#66bb6a", "#ffb74d", "#ab47bc"

# Layouts offered by the editor's "Templates" button. Each is only a starting point:
# picking one copies it into the editor.
TEMPLATES = [
    STARTER,
    {"name": "Big number", "bg": "#0b0d12", "widgets": [
        _t("text", 16, 12, 220, 20, text="{host}", size=16, color=DIM),
        _t("text", 244, 12, 220, 20, text="{time}", size=16, align="right"),
        _t("text", 0, 58, 480, 16, text="BLOCKED TODAY", size=13, color=DIM, align="center"),
        _t("text", 0, 80, 480, 100, text="{blocked_pct}", size=96, color=RED, align="center"),
        _t("text", 0, 190, 480, 20, text="{blocked} of {queries} queries", size=16,
           font="plain", align="center"),
        _t("spark", 0, 232, 480, 88, series="blocked", color=RED, fill="#2a1518", thickness=3),
    ]},
    {"name": "System gauges", "bg": "#0b0d12", "widgets": [
        _t("text", 16, 12, 280, 26, text="{host}", size=22),
        _t("text", 264, 18, 200, 16, text="up {uptime} · load {load}", size=13, color=DIM, align="right"),
        _t("line", 16, 44, 448, 2, color=LINE),
        *[_t("gauge", 16 + i * 114, 62, 106, 62, metric=m, color=c, thickness=10)
          for i, (m, c) in enumerate((("cpu", BLUE), ("mem", GREEN), ("disk", AMBER), ("temp", RED)))],
        *[_t("text", 16 + i * 114, 132, 106, 14, text=label, size=11, color=DIM, align="center")
          for i, label in enumerate(("CPU", "MEMORY", "DISK", "TEMPERATURE"))],
        _t("rect", 16, 162, 448, 144, color=PANEL, radius=10),
        _t("text", 30, 174, 240, 14, text="QUERIES · LAST 24 HOURS", size=11, color=DIM),
        _t("text", 250, 173, 200, 14, text="{queries_hour} this hour", size=12, color=DIM, align="right"),
        _t("spark", 30, 196, 420, 96, series="total", color=BLUE, fill="#16283d"),
    ]},
    {"name": "Clock", "bg": "#0b0d12", "widgets": [
        _t("clock", 20, 24, 272, 272),
        _t("text", 312, 40, 156, 56, text="{time}", size=46, font="light"),
        _t("text", 312, 108, 156, 24, text="{day}", size=20),
        _t("text", 312, 134, 156, 20, text="{date}", size=15, font="plain", color=DIM),
        _t("line", 312, 168, 152, 2, color=LINE),
        _t("text", 312, 184, 156, 14, text="BLOCKED", size=11, color=DIM),
        _t("text", 312, 200, 156, 36, text="{blocked_pct}", size=30, color=RED),
        _t("text", 312, 244, 156, 14, text="QUERIES", size=11, color=DIM),
        _t("text", 312, 260, 156, 28, text="{queries}", size=24),
    ]},
    {"name": "Dial", "bg": "#0d0b14", "widgets": [
        _t("text", 16, 12, 220, 18, text="{host}", size=14, color=DIM),
        _t("text", 244, 12, 220, 18, text="{time}", size=14, align="right"),
        _t("gauge", 120, 32, 240, 206, metric="blocked_pct", style="wide", color=PURPLE,
           track="#241f33", thickness=22),
        _t("text", 0, 186, 480, 16, text="BLOCKED TODAY", size=12, color=DIM, align="center"),
        *[_t("text", i * 160, 252, 160, 28, text=v, size=24, align="center")
          for i, v in enumerate(("{queries}", "{blocked}", "{clients}"))],
        *[_t("text", i * 160, 284, 160, 14, text=v, size=11, color=DIM, align="center")
          for i, v in enumerate(("QUERIES", "BLOCKED", "CLIENTS"))],
        _t("line", 159, 254, 2, 44, direction="vertical", color="#241f33"),
        _t("line", 319, 254, 2, 44, direction="vertical", color="#241f33"),
    ]},
    {"name": "Top lists", "bg": "#0b0d12", "widgets": [
        _t("text", 16, 14, 212, 16, text="TOP BLOCKED", size=12, color=RED),
        _t("text", 252, 14, 212, 16, text="TOP CLIENTS", size=12, color=BLUE),
        _t("line", 16, 34, 212, 2, color="#4a2224"),
        _t("line", 252, 34, 212, 2, color="#1d3550"),
        _t("list", 16, 46, 212, 200, source="top_blocked", size=13, numbered=True),
        _t("list", 252, 46, 212, 200, source="top_clients", size=13, numbered=True),
        _t("rect", 0, 266, 480, 54, color=PANEL, radius=0),
        _t("text", 16, 283, 150, 22, text="{blocked_pct}", size=20, color=RED),
        _t("meter", 110, 288, 230, 14, metric="blocked_pct", segments=23, gap=2, color=RED,
           color2=RED, track=LINE),
        _t("text", 356, 283, 108, 22, text="{time}", size=20, align="right"),
    ]},
    {"name": "Terminal", "bg": "#050a05", "widgets": [
        _t("text", 14, 12, 300, 20, text="PI-HOLE // {host}", font="mono", size=15, color="#33ff66"),
        _t("text", 266, 13, 200, 18, text="{date} {time}", font="mono", size=13, color="#1f8f3a",
           align="right"),
        _t("line", 14, 38, 452, 2, color="#1f8f3a", dash=4),
        *[e for i, (label, m) in enumerate((("CPU", "cpu"), ("MEM", "mem"), ("DISK", "disk"),
                                            ("TEMP", "temp"), ("BLOCK", "blocked_pct")))
          for e in (_t("text", 14, 54 + i * 28, 70, 18, text=label, font="mono", size=14, color="#33ff66"),
                    _t("meter", 84, 55 + i * 28, 300, 16, metric=m, segments=25, gap=2,
                       color="#33ff66", color2="#ff5544", hot_at=80, track="#0f2a14"),
                    _t("text", 392, 54 + i * 28, 74, 18, text="{%s}" % m, font="mono", size=14,
                       color="#33ff66", align="right"))],
        _t("line", 14, 198, 452, 2, color="#1f8f3a", dash=4),
        _t("text", 14, 208, 452, 16, text="> tail blocked.log", font="mono", size=13, color="#1f8f3a"),
        _t("list", 14, 228, 452, 84, source="last_blocked", font="mono", size=13, color="#33ff66"),
    ]},
    {"name": "Paper", "bg": "#f4f1ea", "widgets": [
        _t("text", 20, 16, 280, 34, text="{day}", font="serif", size=28, color="#1d1d1f"),
        _t("text", 20, 52, 280, 20, text="{date}", font="plain", size=16, color="#6b6b6b"),
        _t("text", 290, 14, 170, 60, text="{time}", font="light", size=50, color="#1d1d1f", align="right"),
        _t("line", 20, 88, 440, 1, color="#c9c3b6", thickness=1),
        _t("ring", 20, 104, 120, 120, metric="blocked_pct", color="#d84a3a", track="#e4ded2",
           thickness=12, text_color="#1d1d1f"),
        _t("text", 160, 114, 300, 32, text="{blocked} blocked", font="serif", size=26, color="#1d1d1f"),
        _t("text", 160, 152, 300, 18, text="out of {queries} queries today", font="plain", size=14,
           color="#6b6b6b"),
        _t("text", 160, 174, 300, 18, text="from {clients} devices · {queries_hour} this hour",
           font="plain", size=14, color="#6b6b6b"),
        _t("line", 20, 240, 440, 1, color="#c9c3b6", thickness=1),
        _t("chart", 20, 252, 440, 56, color="#b9c6d2", color2="#d84a3a"),
    ]},
]

def _clean(spec, value):
    kind, default = spec[0], spec[1]
    if kind == "int":
        try:
            return max(spec[2], min(spec[3], int(round(float(value)))))
        except (TypeError, ValueError, OverflowError):
            return default
    if kind == "color":
        return value.lower() if isinstance(value, str) and COLOR_RE.match(value.lower()) else default
    if kind == "str":
        return value.replace("\n", " ")[:spec[2]] if isinstance(value, str) else default
    if kind == "enum":
        return value if value in spec[2] else default
    if kind == "bool":
        return value if isinstance(value, bool) else default
    return default


def new_widget(kind):
    w, h = DEFAULT_SIZE[kind]
    out = {"type": kind, "x": (WIDTH - w) // 2, "y": (HEIGHT - h) // 2, "w": w, "h": h}
    out.update({k: spec[1] for k, spec in TYPES[kind].items()})
    return out


def sanitize(layout):
    """A clean copy of layout, or ValueError if it isn't a screen at all."""
    if not isinstance(layout, dict) or not isinstance(layout.get("widgets"), list):
        raise ValueError("not a screen layout")
    if len(layout["widgets"]) > MAX_WIDGETS:
        raise ValueError(f"too many widgets (at most {MAX_WIDGETS})")
    name = _clean(("str", "", 40), layout.get("name")).strip() or "My screen"
    out = {"name": name, "bg": _clean(("color", "#000000"), layout.get("bg")), "widgets": []}
    for w in layout["widgets"]:
        if not isinstance(w, dict) or w.get("type") not in TYPES:
            continue
        clean = {"type": w["type"]}
        for k, spec in {**GEOMETRY, **TYPES[w["type"]]}.items():
            clean[k] = _clean(spec, w.get(k, spec[1]))
        out["widgets"].append(clean)
    return out


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:32].strip("-")
    return s or "screen"


def meta():
    """Everything the editor needs to know, as JSON-friendly data."""
    return {
        "width": WIDTH, "height": HEIGHT, "max_widgets": MAX_WIDGETS,
        "metrics": {k: list(v) for k, v in METRICS.items()},
        "percents": {k: list(v) for k, v in PERCENTS.items()},
        "sources": SOURCES, "series": SERIES, "fonts": list(FONTS),
        "types": {t: {k: list(spec) for k, spec in props.items()} for t, props in TYPES.items()},
        "new": {t: new_widget(t) for t in TYPES},
        "sample": {"hourly": SAMPLE_HOURLY, "lists": SAMPLE_LISTS},
        "starter": sanitize(STARTER),
        "templates": [sanitize(t) for t in TEMPLATES],
    }
