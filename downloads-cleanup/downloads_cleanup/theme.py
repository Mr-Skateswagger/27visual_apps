"""A modern flat look for Tkinter, with no extra installs.

Tk can't draw rounded corners or anti-aliased icons on its own, so we draw them
ourselves: each shape is described as a signed-distance function, rendered into
an RGBA PNG in memory, and handed to ttk as an image element. That gives smooth
rounded buttons, cards, inputs, checkboxes and icons that look the same on Mac,
Windows and Linux.
"""

from __future__ import annotations

import base64
import math
import struct
import sys
import tkinter as tk
import zlib
from tkinter import font as tkfont
from tkinter import ttk

C = {
    "bg": "#F4F5F9",
    "surface": "#FFFFFF",
    "inset": "#F6F7FB",
    "border": "#E6E8EF",
    "border_strong": "#D4D8E2",
    "text": "#0F172A",
    "muted": "#64748B",
    "subtle": "#94A3B8",
    "accent": "#4F46E5",
    "accent_hover": "#4338CA",
    "accent_pressed": "#3730A3",
    "accent_2": "#7C3AED",
    "accent_soft": "#EEF2FF",
    "accent_soft_2": "#E0E7FF",
    "hover": "#F1F3F9",
    "pressed": "#E8EBF3",
    "disabled_bg": "#ECEEF3",
    "disabled_fg": "#A3ACBD",
    "success": "#059669",
    "track": "#EDEFF5",
}

# One colour per file type in the "Space by type" chart.
CHART = ["#6366F1", "#06B6D4", "#F59E0B", "#10B981", "#EC4899", "#8B5CF6",
         "#F97316", "#14B8A6", "#EF4444", "#84CC16", "#0EA5E9", "#A855F7", "#94A3B8"]


# --------------------------------------------------------------------------- drawing

def _rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def rrect(x0, y0, x1, y1, r):
    """Signed distance to a rounded rectangle (negative inside)."""
    cx, cy, hw, hh = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2

    def d(px, py):
        qx, qy = abs(px - cx) - hw + r, abs(py - cy) - hh + r
        return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r
    return d


def polyline(points, width):
    """Signed distance to a stroked polyline with round caps."""
    segs = list(zip(points, points[1:]))

    def d(px, py):
        best = 1e9
        for (ax, ay), (bx, by) in segs:
            vx, vy, wx, wy = bx - ax, by - ay, px - ax, py - ay
            t = max(0.0, min(1.0, (wx * vx + wy * vy) / ((vx * vx + vy * vy) or 1)))
            best = min(best, math.hypot(wx - vx * t, wy - vy * t))
        return best - width / 2
    return d


def stroke(sdf, width):
    return lambda px, py: abs(sdf(px, py)) - width / 2


def union(*sdfs):
    return lambda px, py: min(f(px, py) for f in sdfs)


def subtract(a, b):
    return lambda px, py: max(a(px, py), -b(px, py))


def render(w: int, h: int, layers, scale: float = 1.0) -> bytes:
    """Rasterise [(sdf, colour), ...] into RGBA PNG bytes. Shapes use 1x units."""
    W, H = max(1, round(w * scale)), max(1, round(h * scale))
    rows = []
    top_sdf, top_colour = layers[-1]
    top_rgb = None if callable(top_colour) else bytes(round(c * 255) for c in _rgb(top_colour))
    for y in range(H):
        row = bytearray(b"\x00")
        for x in range(W):
            px, py = (x + 0.5) / scale, (y + 0.5) / scale
            # Fast path: pixel fully inside the top solid layer hides everything below.
            if top_rgb is not None and top_sdf(px, py) * scale <= -0.5:
                row += top_rgb + b"\xff"
                continue
            r = g = b = a = 0.0
            for sdf, colour in layers:
                cov = 0.5 - sdf(px, py) * scale
                if cov <= 0:
                    continue
                cov = min(cov, 1.0)
                cr, cg, cb = colour(px, py) if callable(colour) else _rgb(colour)
                na = cov + a * (1 - cov)
                r = (cr * cov + r * a * (1 - cov)) / na
                g = (cg * cov + g * a * (1 - cov)) / na
                b = (cb * cov + b * a * (1 - cov)) / na
                a = na
            row += bytes((round(r * 255), round(g * 255), round(b * 255), round(a * 255)))
        rows.append(bytes(row))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


def box(w, h, r, fill, border=None, bw=1.0):
    """Layers for a rounded box filling the whole image, with an optional border."""
    if border is None:
        return [(rrect(0, 0, w, h, r), fill)]
    return [(rrect(0, 0, w, h, r), border),
            (rrect(bw, bw, w - bw, h - bw, max(r - bw, 0)), fill)]


# --------------------------------------------------------------------------- icons (18x18)

def _icon(name: str):
    s = 1.6
    if name == "overview":
        return union(*[stroke(rrect(x, y, x + 5.5, y + 5.5, 1.6), s)
                       for x in (2.75, 9.75) for y in (2.75, 9.75)])
    if name == "organize":
        body = union(rrect(2.5, 4, 8.5, 8, 1.5), rrect(2.5, 6, 15.5, 14.5, 2))
        return stroke(body, s)
    if name == "duplicates":
        front = rrect(2.5, 6, 11.5, 15.5, 2)
        back = stroke(rrect(6.5, 2.5, 15.5, 12, 2), s)
        return union(subtract(back, lambda x, y: front(x, y) - 0.2), stroke(front, s))
    if name == "space":
        return union(polyline([(3, 10.5), (3, 15), (15, 15), (15, 10.5)], s),
                     polyline([(9, 2.8), (9, 11.5)], s),
                     polyline([(5.5, 6.2), (9, 2.8), (12.5, 6.2)], s))
    if name == "undo":
        def arc(px, py):
            if px >= 10:
                return abs(math.hypot(px - 10, py - 10) - 4.5) - s / 2
            return min(math.hypot(px - 10, py - 5.5), math.hypot(px - 10, py - 14.5)) - s / 2
        return union(arc, polyline([(4, 5.5), (10, 5.5)], s), polyline([(6.5, 14.5), (10, 14.5)], s),
                     polyline([(6.8, 2.7), (4, 5.5), (6.8, 8.3)], s))
    if name == "folder":
        return stroke(union(rrect(2.5, 4, 8.5, 8, 1.5), rrect(2.5, 6, 15.5, 14.5, 2)), s)
    raise KeyError(name)


# --------------------------------------------------------------------------- fonts

def _family(root: tk.Misc) -> str:
    families = set(tkfont.families(root))
    if sys.platform == "darwin":
        prefs = ["SF Pro Text", "SF Pro", "Helvetica Neue"]
    elif sys.platform.startswith("win"):
        prefs = ["Segoe UI Variable Text", "Segoe UI"]
    else:
        prefs = ["Inter", "Cantarell", "Ubuntu", "Noto Sans", "DejaVu Sans"]
    for f in prefs:
        if f in families:
            return f
    return tkfont.nametofont("TkDefaultFont").actual("family")


# --------------------------------------------------------------------------- theme

class Theme:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.images: dict[str, tk.PhotoImage] = {}
        dpi_scale = root.winfo_fpixels("1i") / 96
        self.scale = max(1.0, round(dpi_scale * 2) / 2)

        fam = _family(root)
        base = 13 if sys.platform == "darwin" else 10
        self.font = {
            "body": (fam, base),
            "body_bold": (fam, base, "bold"),
            "small": (fam, base - 1),
            "small_bold": (fam, base - 1, "bold"),
            "h2": (fam, base + 2, "bold"),
            "title": (fam, base + 10, "bold"),
            "stat": (fam, base + 9, "bold"),
            "brand": (fam, base + 2, "bold"),
        }
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont"):
            try:
                tkfont.nametofont(name).configure(family=fam, size=base)
            except tk.TclError:
                pass
        self._style()

    # ---- images
    def image(self, key: str, w: int, h: int, layers) -> tk.PhotoImage:
        if key not in self.images:
            data = base64.b64encode(render(w, h, layers, self.scale))
            self.images[key] = tk.PhotoImage(master=self.root, data=data, format="png")
        return self.images[key]

    def icon(self, name: str, colour: str, size: int = 18) -> tk.PhotoImage:
        k = size / 18
        sdf = _icon(name)
        return self.image(f"icon-{name}-{colour}-{size}", size, size,
                          [(lambda x, y: sdf(x / k, y / k) * k, colour)])

    def logo(self, size: int = 34) -> tk.PhotoImage:
        """Gradient rounded square with a 'download into tray' glyph."""
        a, b = _rgb(C["accent"]), _rgb(C["accent_2"])

        def grad(x, y):
            t = (x + y) / (2 * size)
            return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))
        glyph = union(polyline([(3, 10.5), (3, 15), (15, 15), (15, 10.5)], 1.7),
                      polyline([(9, 2.8), (9, 11.0)], 1.7),
                      polyline([(5.5, 7.6), (9, 11.0), (12.5, 7.6)], 1.7))
        k, off = size * 0.6 / 18, size * 0.2
        return self.image(f"logo-{size}", size, size, [
            (rrect(0, 0, size, size, size * 0.28), grad),
            (lambda x, y: glyph((x - off) / k, (y - off) / k) * k, "#FFFFFF"),
        ])

    def _element(self, name, w, h, r, states, border=None, padding=None):
        """Create a stretchable rounded image element. states: [(statespec, layers)]."""
        imgs = [self.image(f"{name}-{i}", w, h, layers) for i, (_, layers) in enumerate(states)]
        specs = [(spec, img) for (spec, _), img in zip(states[1:], imgs[1:])]
        b = round((border if border is not None else r + 1) * self.scale)
        kw = {"border": b, "sticky": "nsew"}
        if padding is not None:
            kw["padding"] = padding
        self.style.element_create(name, "image", imgs[0], *specs, **kw)

    # ---- ttk styles
    def _style(self) -> None:
        st = self.style = ttk.Style(self.root)
        st.theme_use("clam")
        f = self.font
        self.root.configure(bg=C["bg"])
        self.root.option_add("*TCombobox*Listbox.font", f["body"])
        self.root.option_add("*TCombobox*Listbox.background", C["surface"])
        self.root.option_add("*TCombobox*Listbox.foreground", C["text"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", C["accent_soft_2"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", C["text"])
        self.root.option_add("*TCombobox*Listbox.borderWidth", 0)
        self.root.option_add("*TCombobox*Listbox.relief", "flat")

        st.configure(".", background=C["bg"], foreground=C["text"], font=f["body"],
                     bordercolor=C["border"], lightcolor=C["surface"], darkcolor=C["surface"],
                     troughcolor=C["track"], focuscolor=C["accent"], selectbackground=C["accent_soft_2"],
                     selectforeground=C["text"], insertcolor=C["text"])

        # Frames and cards
        st.configure("TFrame", background=C["bg"])
        st.configure("Sidebar.TFrame", background=C["surface"])
        st.configure("Line.TFrame", background=C["border"])
        # Element images are stretched by tiling their middle, so make them large
        # enough that big cards and buttons need only a few tiles (much faster).
        S = 100
        self._element("Card.bg", S, S, 12, [("", box(S, S, 12, C["surface"], C["border"]))],
                      border=13)
        st.layout("Card.TFrame", [("Card.bg", {"sticky": "nsew"})])
        st.configure("Card.TFrame", background=C["bg"])
        self._element("Inset.bg", 96, 96, 10, [("", box(96, 96, 10, C["inset"]))], border=11)
        st.layout("Inset.TFrame", [("Inset.bg", {"sticky": "nsew"})])
        st.configure("Inset.TFrame", background=C["surface"])
        st.configure("Plain.Card.TFrame", background=C["surface"], padding=0)
        st.layout("Plain.Card.TFrame", [("Frame.border", {"sticky": "nsew"})])

        # Labels
        for prefix, bg in (("", C["bg"]), ("Card.", C["surface"]), ("Sidebar.", C["surface"]),
                           ("Inset.", C["inset"])):
            st.configure(f"{prefix}TLabel", background=bg, foreground=C["text"], font=f["body"])
            st.configure(f"Muted.{prefix}TLabel", foreground=C["muted"])
            st.configure(f"Small.{prefix}TLabel", foreground=C["muted"], font=f["small"])
            st.configure(f"Caption.{prefix}TLabel", foreground=C["subtle"], font=f["small_bold"])
            st.configure(f"Bold.{prefix}TLabel", font=f["body_bold"])
            st.configure(f"H2.{prefix}TLabel", font=f["h2"])
            st.configure(f"Title.{prefix}TLabel", font=f["title"])
            st.configure(f"Stat.{prefix}TLabel", font=f["stat"])
            st.configure(f"Brand.{prefix}TLabel", font=f["brand"])
            st.configure(f"Success.{prefix}TLabel", foreground=C["success"], font=f["body_bold"])

        # Buttons
        BW, B, R = 96, 40, 8
        btn_layout = lambda bg: [(bg, {"sticky": "nsew", "children": [  # noqa: E731
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})]
        self._element("Accent.bg", BW, B, R, [
            ("", box(BW, B, R, C["accent"])),
            ("disabled", box(BW, B, R, C["disabled_bg"])),
            ("pressed", box(BW, B, R, C["accent_pressed"])),
            ("active", box(BW, B, R, C["accent_hover"])),
        ])
        st.layout("Accent.TButton", btn_layout("Accent.bg"))
        st.configure("Accent.TButton", background=C["surface"], foreground="#FFFFFF", font=f["body_bold"], padding=(18, 9),
                     anchor="center")
        st.map("Accent.TButton", foreground=[("disabled", C["disabled_fg"])])

        self._element("Secondary.bg", BW, B, R, [
            ("", box(BW, B, R, C["surface"], C["border_strong"])),
            ("disabled", box(BW, B, R, C["surface"], C["border"])),
            ("pressed", box(BW, B, R, C["pressed"], C["border_strong"])),
            ("active", box(BW, B, R, C["hover"], C["border_strong"])),
        ])
        st.layout("Secondary.TButton", btn_layout("Secondary.bg"))
        st.configure("Secondary.TButton", background=C["surface"], foreground=C["text"], font=f["body"], padding=(14, 8),
                     anchor="center")
        st.map("Secondary.TButton", foreground=[("disabled", C["disabled_fg"])])
        st.layout("SecondarySmall.TButton", btn_layout("Secondary.bg"))
        st.configure("SecondarySmall.TButton", background=C["inset"], foreground=C["text"], font=f["small"],
                     padding=(10, 5), anchor="center")

        self._element("Soft.bg", BW, B, R, [
            ("", box(BW, B, R, C["accent_soft"])),
            ("pressed", box(BW, B, R, C["accent_soft_2"])),
            ("active", box(BW, B, R, C["accent_soft_2"])),
        ])
        st.layout("Soft.TButton", btn_layout("Soft.bg"))
        st.layout("SoftSmall.TButton", btn_layout("Soft.bg"))
        st.configure("SoftSmall.TButton", background=C["surface"], foreground=C["accent"],
                     font=f["small_bold"], padding=(12, 5), anchor="center")
        st.configure("Soft.TButton", background=C["surface"], foreground=C["accent"], font=f["body_bold"], padding=(14, 7),
                     anchor="center")

        self._element("Nav.bg", BW, B, R, [
            ("", box(BW, B, R, C["surface"])),
            ("pressed", box(BW, B, R, C["pressed"])),
            ("active", box(BW, B, R, C["hover"])),
        ])
        st.layout("Nav.TButton", btn_layout("Nav.bg"))
        st.configure("Nav.TButton", background=C["surface"], foreground=C["muted"], font=f["body"], padding=(12, 9),
                     anchor="w")
        st.map("Nav.TButton", foreground=[("active", C["text"])])
        self._element("NavOn.bg", BW, B, R, [("", box(BW, B, R, C["accent_soft"]))])
        st.layout("NavOn.TButton", btn_layout("NavOn.bg"))
        st.configure("NavOn.TButton", background=C["surface"], foreground=C["accent"], font=f["body_bold"],
                     padding=(12, 9), anchor="w")

        # Inputs
        self._element("Field.bg", BW, B, R, [
            ("", box(BW, B, R, C["surface"], C["border_strong"])),
            ("disabled", box(BW, B, R, C["inset"], C["border"])),
            ("focus", box(BW, B, R, C["surface"], C["accent"], 1.6)),
            ("hover", box(BW, B, R, C["surface"], C["subtle"])),
        ])
        st.layout("TEntry", [("Field.bg", {"sticky": "nsew", "children": [
            ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
        st.configure("TEntry", background=C["surface"], padding=(10, 7), foreground=C["text"], font=f["body"])

        chevron = polyline([(3, 4.5), (6, 7.5), (9, 4.5)], 1.6)
        st.element_create("Chevron.arrow", "image",
                          self.image("chevron", 12, 12, [(chevron, C["muted"])]), sticky="")
        st.layout("TCombobox", [("Field.bg", {"sticky": "nsew", "children": [
            ("Combobox.padding", {"sticky": "nsew", "children": [
                ("Chevron.arrow", {"side": "right", "sticky": ""}),
                ("Combobox.textarea", {"sticky": "nsew"})]})]})])
        st.configure("TCombobox", background=C["surface"], padding=(10, 7), foreground=C["text"], arrowsize=12)
        st.map("TCombobox", fieldbackground=[("readonly", C["surface"])],
               selectbackground=[("readonly", C["surface"])],
               selectforeground=[("readonly", C["text"])],
               foreground=[("readonly", C["text"])])

        # Checkbox
        K = 18
        tick = polyline([(5, 9.3), (7.9, 12.2), (13, 6.4)], 2.0)
        self._element("Check.indicator", K, K, 5, [
            ("", box(K, K, 5, C["surface"], C["border_strong"], 1.3)),
            ("selected", box(K, K, 5, C["accent"]) + [(tick, "#FFFFFF")]),
            ("active", box(K, K, 5, C["surface"], C["accent"], 1.3)),
        ], border=0)
        for prefix, bg in (("", C["surface"]), ("Bg.", C["bg"])):
            st.layout(f"{prefix}TCheckbutton", [
                ("Check.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.padding", {"sticky": "nsew", "children": [
                    ("Checkbutton.label", {"sticky": "nsew"})]})])
            st.configure(f"{prefix}TCheckbutton", background=bg, foreground=C["text"],
                         padding=(8, 2, 0, 2), font=f["body"])
            st.map(f"{prefix}TCheckbutton", background=[("active", bg)])

        # Table
        st.layout("Treeview", [("Treeview.treearea", {"sticky": "nsew"})])
        st.configure("Treeview", background=C["surface"], fieldbackground=C["surface"],
                     foreground=C["text"], borderwidth=0, font=f["body"],
                     rowheight=round(32 * self.scale))
        st.map("Treeview", background=[("selected", C["accent_soft_2"])],
               foreground=[("selected", C["text"])])
        st.configure("Treeview.Heading", background=C["surface"], foreground=C["subtle"],
                     font=f["small_bold"], relief="flat", borderwidth=0, padding=(6, 8),
                     bordercolor=C["surface"], lightcolor=C["surface"], darkcolor=C["surface"])
        st.map("Treeview.Heading", background=[("active", C["surface"])],
               foreground=[("active", C["muted"])])

        # Scrollbar: slim pill, no arrows
        self._element("Pill.Vertical.Scrollbar.thumb", 10, 96, 4, [
            ("", [(rrect(2, 1, 8, 95, 3), C["border_strong"])]),
            ("pressed", [(rrect(2, 1, 8, 95, 3), C["subtle"])]),
            ("active", [(rrect(2, 1, 8, 95, 3), C["subtle"])]),
        ], border=5)
        st.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Pill.Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nsew"})]})])
        st.configure("Vertical.TScrollbar", troughcolor=C["surface"], background=C["surface"],
                     bordercolor=C["surface"], lightcolor=C["surface"], darkcolor=C["surface"],
                     borderwidth=0, arrowsize=10, gripcount=0)

        # Thin progress bar
        st.configure("Thin.Horizontal.TProgressbar", thickness=3, background=C["accent"],
                     troughcolor=C["bg"], bordercolor=C["bg"], lightcolor=C["accent"],
                     darkcolor=C["accent"], borderwidth=0)
