"""Look and feel of the desktop app: colours, fonts and ttk styles.

Plain tkinter only. The rounded shapes are small PNGs generated at start-up, so
the app needs no image library and stays sharp at any display scaling. The logo
and window icon are PNGs in the assets folder, one per size.
"""
from __future__ import annotations

import base64
import struct
import sys
import tkinter as tk
import zlib
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk
from typing import Dict, Optional

# brand
BLUE, BLUE_HOVER, BLUE_DOWN = "#2D76AB", "#256593", "#1D5279"
YELLOW = "#FCE35A"
NAVY, NAVY_LIGHT, NAVY_HOVER = "#12304A", "#21496A", "#193D5B"

PAGE, SURFACE, SUBTLE, TINT = "#F2F5F8", "#FFFFFF", "#F6F9FB", "#E6F0F7"
LINE, LINE_STRONG = "#DCE4EB", "#BCC9D4"
INK, MUTED, DISABLED = "#1B2B38", "#566878", "#8E9CA8"
ON_NAVY, ON_NAVY_MUTED = "#FFFFFF", "#AFC5D6"
GOOD, WARN, BAD = "#1B7A43", "#8F5B00", "#B3261E"

ASSETS = Path(__file__).parent / "assets"
LOGO_WIDTHS = (200, 250, 300, 400)   # 100, 125, 150 and 200 % display scaling
ICON_SIZES = (256, 64, 48, 32, 16)


def enable_high_dpi() -> None:
    """Ask Windows for real pixels, so text is not blurred by display scaling. Call before Tk()."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass   # older Windows, or already set by the host process


def use_own_taskbar_icon() -> None:
    """Without its own id, Windows shows the Python icon on the taskbar. Call before Tk()."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FalconInformatics.Squid")
        except (AttributeError, OSError):
            pass


def _rgb(colour: str):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _png(width: int, height: int, pixels: bytes) -> bytes:
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    raw = b"".join(b"\0" + pixels[y * width * 4:(y + 1) * width * 4] for y in range(height))
    head = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class Theme:
    """Applies the styles to a Tk root and keeps the generated images alive."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)
        self._images: Dict[tuple, tk.PhotoImage] = {}
        self._fonts()
        self._styles()

    def px(self, n: float) -> int:
        return max(1, round(n * self.scale))

    # ------------------------------------------------------------ images
    def _photo(self, key, width, height, pixel, grow=(0, 0)) -> tk.PhotoImage:
        """Image from a pixel function. grow repeats the middle column and row that many times."""
        key = (key, grow)
        if key not in self._images:
            rows = []
            for y in range(height):
                row = [bytes(pixel(x + 0.5, y + 0.5)) for x in range(width)]
                mid = width // 2
                rows.append(b"".join(row[:mid]) + row[mid] * grow[0] + b"".join(row[mid:]))
            mid = height // 2
            data = b"".join(rows[:mid]) + rows[mid] * grow[1] + b"".join(rows[mid:])
            self._images[key] = tk.PhotoImage(
                master=self.root, data=base64.b64encode(_png(width + grow[0], height + grow[1], data)))
        return self._images[key]

    def shape(self, width: int, height: int, radius: float, fill: str, border: Optional[str] = None,
              line: float = 1, grow=(0, 0)) -> tk.PhotoImage:
        """Anti-aliased rounded rectangle; sizes are real pixels."""
        f, b = _rgb(fill), _rgb(border or fill)

        def pixel(x, y):
            dx = abs(x - width / 2) - (width / 2 - radius)
            dy = abs(y - height / 2) - (height / 2 - radius)
            dist = (max(dx, 0) ** 2 + max(dy, 0) ** 2) ** 0.5 + min(max(dx, dy), 0) - radius
            outer = min(max(0.5 - dist, 0), 1)
            inner = min(max(0.5 - dist - line, 0), 1) if border else 1
            return [round(b[i] + (f[i] - b[i]) * inner) for i in range(3)] + [round(outer * 255)]
        return self._photo((width, height, radius, fill, border, line), width, height, pixel, grow)

    def dot(self, size: int, fill: str) -> tk.PhotoImage:
        n = self.px(size)
        return self.shape(n, n, n / 2, fill)

    def _asset(self, name: str) -> tk.PhotoImage:
        if name not in self._images:
            self._images[name] = tk.PhotoImage(master=self.root, file=str(ASSETS / name))
        return self._images[name]

    def logo(self) -> tk.PhotoImage:
        """The widest logo that fits the sidebar at this display scaling."""
        fitting = [w for w in LOGO_WIDTHS if w <= self.px(LOGO_WIDTHS[0])]
        return self._asset(f"logo_{max(fitting)}.png")

    def icons(self):
        return [self._asset(f"icon_{n}.png") for n in ICON_SIZES]

    def _chevron(self, colour: str) -> tk.PhotoImage:
        w, h, s = self.px(24), self.px(12), self.scale
        cx, cy, c = w / 2 - 2 * s, h / 2, _rgb(colour)

        def pixel(x, y):
            u = abs(x - cx)
            v = y - (cy + 2 * s)
            t = min(max((u - v) / 2, 0), 4 * s)
            dist = ((u - t) ** 2 + (v + t) ** 2) ** 0.5
            return list(c) + [round(min(max(0.8 * s + 0.5 - dist, 0), 1) * 255)]
        return self._photo(("chevron", colour), w, h, pixel)

    # ------------------------------------------------------------ fonts
    def _fonts(self):
        installed = set(tkfont.families(self.root))
        default = tkfont.nametofont("TkDefaultFont", self.root).actual("family")
        text = "Segoe UI" if "Segoe UI" in installed else default
        semi = "Segoe UI Semibold" if "Segoe UI Semibold" in installed else None

        def make(size, strong=False):
            if strong and semi:
                return tkfont.Font(self.root, family=semi, size=size)
            return tkfont.Font(self.root, family=text, size=size, weight="bold" if strong else "normal")
        self.body, self.strong = make(10), make(10, True)
        self.small, self.small_strong = make(9), make(9, True)
        self.section, self.title = make(11, True), make(17, True)
        self.number, self.brand = make(18, True), make(16, True)

    # ------------------------------------------------------------ styles
    def _image_element(self, style, name, radius, default, *states, line=1, grow=(160, 32)):
        """Stretchable rounded background. default and states hold (fill, border) pairs.

        ttk tiles the middle of the image to fill the widget, so ``grow`` should be near the
        widget's real size: a tiny middle means thousands of draws and a very slow repaint.
        """
        r = self.px(radius)
        n = 2 * r + self.px(4)
        grow = (self.px(grow[0]), self.px(grow[1]))

        def img(fill, border):
            return self.shape(n, n, r, fill, border, max(1, line * self.scale), grow)
        specs = [tuple(flags) + (img(*colours),) for flags, colours in states]
        style.element_create(name, "image", img(*default), *specs, border=r, padding=0, sticky="nsew",
                             width=2 * r, height=2 * r)

    def _button(self, style, name, fg, default, hover, down, off, pad=(16, 7), focus=INK):
        element = f"{name}.bg"
        self._image_element(style, element, 6, default, (("disabled",), off), (("pressed",), down),
                            (("focus",), (hover[0], focus)), (("active",), hover))
        style.layout(name, [(element, {"sticky": "nswe", "children": [
            ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])
        style.configure(name, foreground=fg, background=SURFACE, font=self.strong, anchor="center",
                        width=0, padding=(self.px(pad[0]), self.px(pad[1])))
        style.map(name, foreground=[("disabled", DISABLED)], background=[])

    def _styles(self):
        px, root = self.px, self.root
        s = self.style = ttk.Style(root)
        s.theme_use("clam")
        root.configure(background=PAGE)
        s.configure(".", background=PAGE, foreground=INK, font=self.body, borderwidth=0, focuscolor=BLUE)

        # surfaces
        s.configure("TFrame", background=PAGE)
        s.configure("Surface.TFrame", background=SURFACE)
        s.configure("Nav.TFrame", background=NAVY)
        self._image_element(s, "Card.bg", 9, (SURFACE, LINE), grow=(560, 320))
        s.layout("Card.TFrame", [("Card.bg", {"sticky": "nswe"})])
        s.configure("Card.TFrame", background=PAGE)

        # text
        for name, bg, fg, font in (
                ("Title", PAGE, INK, self.title), ("Subtitle", PAGE, MUTED, self.body),
                ("Status", PAGE, MUTED, self.small),
                ("Body", SURFACE, INK, self.body), ("Muted", SURFACE, MUTED, self.small),
                ("Section", SURFACE, INK, self.section), ("Number", SURFACE, INK, self.number),
                ("Field", SURFACE, INK, self.strong), ("Hero", SURFACE, INK, self.title),
                ("Brand", NAVY, ON_NAVY, self.brand), ("Nav", NAVY, ON_NAVY, self.body),
                ("NavMuted", NAVY, ON_NAVY_MUTED, self.small), ("NavHead", NAVY, ON_NAVY_MUTED, self.small_strong)):
            s.configure(f"{name}.TLabel", background=bg, foreground=fg, font=font)

        # buttons
        off = ("#EDF1F4", "#E1E7EC")
        self._button(s, "Primary.TButton", "#FFFFFF", (BLUE, BLUE), (BLUE_HOVER, BLUE_HOVER),
                     (BLUE_DOWN, BLUE_DOWN), off)
        self._button(s, "Secondary.TButton", INK, (SURFACE, LINE_STRONG), (TINT, BLUE), ("#D5E5F0", BLUE), off,
                     focus=BLUE)

        # sidebar navigation and entity tabs are radio buttons without the indicator
        def tab(name, fg, bg, pad, font, default, *states):
            self._image_element(s, f"{name}.bg", 6, default, *states)
            s.layout(name, [(f"{name}.bg", {"sticky": "nswe", "children": [
                ("Radiobutton.padding", {"sticky": "nswe", "children": [
                    ("Radiobutton.label", {"sticky": "nswe"})]})]})])
            s.configure(name, foreground=fg, background=bg, font=font, padding=(px(pad[0]), px(pad[1])))
            s.map(name, background=[], indicatorcolor=[])
        tab("Nav.TRadiobutton", ON_NAVY, NAVY, (12, 9), self.strong, (NAVY, NAVY),
            (("focus",), (NAVY_LIGHT, ON_NAVY_MUTED)), (("selected",), (NAVY_LIGHT, NAVY_LIGHT)),
            (("active",), (NAVY_HOVER, NAVY_HOVER)))
        tab("Tab.TRadiobutton", INK, PAGE, (12, 5), self.small_strong, (SURFACE, LINE),
            (("selected", "focus"), (BLUE, INK)), (("selected",), (BLUE, BLUE)), (("focus",), (TINT, BLUE)),
            (("active",), (TINT, LINE_STRONG)))
        s.map("Tab.TRadiobutton", foreground=[("selected", "#FFFFFF")])

        # ERP choices
        self._image_element(s, "Choice.bg", 8, (SURFACE, LINE_STRONG), (("selected",), (TINT, BLUE)),
                            (("focus",), (SURFACE, BLUE)), (("active",), (SUBTLE, BLUE)), line=1.5, grow=(260, 50))
        s.layout("Choice.TFrame", [("Choice.bg", {"sticky": "nswe"})])
        s.configure("Choice.TFrame", background=PAGE)
        for name, fg, font in (("ChoiceTitle.TLabel", INK, self.strong), ("ChoiceSub.TLabel", MUTED, self.small)):
            s.configure(name, foreground=fg, font=font, background=SURFACE)
            s.map(name, background=[("selected", TINT), ("focus", SURFACE), ("active", SUBTLE)])

        # inputs
        self._image_element(s, "Input.bg", 5, (SURFACE, LINE_STRONG), (("disabled",), off),
                            (("focus",), (SURFACE, BLUE)), (("active",), (SURFACE, MUTED)))
        s.element_create("Input.arrow", "image", self._chevron(MUTED), sticky="")
        s.layout("TEntry", [("Input.bg", {"sticky": "nswe", "children": [
            ("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
        s.layout("TCombobox", [("Input.bg", {"sticky": "nswe", "children": [
            ("Input.arrow", {"side": "right", "sticky": "ns"}),
            ("Combobox.padding", {"expand": "1", "sticky": "nswe", "children": [
                ("Combobox.textarea", {"sticky": "nswe"})]})]})])
        for name in ("TEntry", "TCombobox"):
            s.configure(name, background=SURFACE, fieldbackground=SURFACE, foreground=INK, insertcolor=INK,
                        padding=(px(9), px(6)), selectbackground=SURFACE if name == "TCombobox" else BLUE,
                        selectforeground=INK if name == "TCombobox" else "#FFFFFF")
            s.map(name, background=[], fieldbackground=[], foreground=[("disabled", DISABLED)])
        for opt, value in (("background", SURFACE), ("foreground", INK), ("selectBackground", BLUE),
                           ("selectForeground", "#FFFFFF"), ("font", self.body), ("borderWidth", 0)):
            root.option_add(f"*TCombobox*Listbox.{opt}", value)

        # tables
        s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        s.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=INK, font=self.body,
                    rowheight=self.body.metrics("linespace") + px(9))
        s.map("Treeview", background=[("selected", "#CFE2F0")], foreground=[("selected", INK)])
        s.configure("Treeview.Cell", padding=(px(4), 0))
        s.configure("Treeview.Heading", background="#EAF0F5", foreground="#3C4F5F", font=self.small_strong,
                    relief="flat", borderwidth=0, padding=(px(8), px(6)))
        s.map("Treeview.Heading", background=[("active", "#DEE8F0")], relief=[])

        # scrollbars: a slim rounded thumb, no arrows
        for orient, sticky in (("Vertical", "ns"), ("Horizontal", "ew")):
            name = f"{orient}.TScrollbar"
            self._image_element(s, f"{name}.pill", 4, ("#C3CFD9", None), (("pressed",), (MUTED, None)),
                                (("active",), ("#94A5B3", None)),
                                grow=(1, 160) if orient == "Vertical" else (160, 1))
            s.layout(name, [(f"{orient}.Scrollbar.trough", {"sticky": sticky, "children": [
                (f"{name}.pill", {"expand": "1", "sticky": "nswe"})]})])
            s.configure(name, troughcolor=SURFACE, background=SURFACE, bordercolor=SURFACE, lightcolor=SURFACE,
                        darkcolor=SURFACE, borderwidth=0, relief="flat")

        s.configure("TPanedwindow", background=PAGE)
        s.configure("Sash", sashthickness=px(12), gripcount=0, background=PAGE, bordercolor=PAGE, lightcolor=PAGE,
                    darkcolor=PAGE)
        s.configure("Busy.Horizontal.TProgressbar", troughcolor=LINE, background=BLUE, bordercolor=LINE,
                    lightcolor=BLUE, darkcolor=BLUE, thickness=px(4))
