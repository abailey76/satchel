"""Satchel's look: an ink-blue sidebar like a bag's lining, verdigris (aged copper) for
actions, brass for things that need your attention. Pure ttk, no extra packages."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# Palette
INK = "#1D2A33"          # sidebar
INK_RAISED = "#2A3B47"   # sidebar hover / selected
INK_TEXT = "#C9D3D9"     # sidebar text
INK_MUTED = "#7F909B"
PAGE = "#F2F4F5"         # content background
SURFACE = "#FFFFFF"      # tables, fields
STRIPE = "#F7F9F9"
LINE = "#D8DEE2"
TEXT = "#1E2A31"
MUTED = "#66737C"
VERDIGRIS = "#2E8A7E"    # primary actions, selection
VERDIGRIS_DARK = "#25736A"
VERDIGRIS_TINT = "#D5EBE7"
BRASS = "#B07F22"        # updates, badges
BRASS_TINT = "#F6EBD3"
RUST = "#AD4F1A"         # problems


def _family() -> str:
    if sys.platform == "win32":
        return "Segoe UI"
    if sys.platform == "darwin":
        return "Helvetica Neue"
    return tkfont.nametofont("TkDefaultFont").actual("family")


class Fonts:
    def __init__(self, root: tk.Misc) -> None:
        fam = _family()
        base = 10 if sys.platform == "win32" else 13 if sys.platform == "darwin" else 10
        self.body = tkfont.Font(root, family=fam, size=base)
        self.small = tkfont.Font(root, family=fam, size=base - 1)
        self.strong = tkfont.Font(root, family=fam, size=base, weight="bold")
        self.title = tkfont.Font(root, family=fam, size=base + 8, weight="bold")
        self.section = tkfont.Font(root, family=fam, size=base + 2, weight="bold")
        self.nav = tkfont.Font(root, family=fam, size=base + 1)
        self.wordmark = tkfont.Font(root, family=fam, size=base + 6, weight="bold")
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            try:
                tkfont.nametofont(name).configure(family=fam, size=base)
            except tk.TclError:
                pass


def apply(root: tk.Tk) -> Fonts:
    fonts = Fonts(root)
    root.configure(background=PAGE)
    s = ttk.Style(root)
    s.theme_use("clam")   # the one built-in theme that honours custom colours on every OS

    s.configure(".", background=PAGE, foreground=TEXT, font=fonts.body, bordercolor=LINE,
                lightcolor=PAGE, darkcolor=PAGE, troughcolor=PAGE, focuscolor=VERDIGRIS,
                selectbackground=VERDIGRIS, selectforeground="#FFFFFF")
    s.configure("TFrame", background=PAGE)
    s.configure("Surface.TFrame", background=SURFACE)
    s.configure("TLabel", background=PAGE, foreground=TEXT)
    s.configure("Muted.TLabel", foreground=MUTED, font=fonts.small)
    s.configure("Title.TLabel", font=fonts.title)
    s.configure("Section.TLabel", font=fonts.section)
    s.configure("Strong.TLabel", font=fonts.strong)

    # Buttons: quiet secondary by default, verdigris for the main action on a page.
    s.configure("TButton", background=SURFACE, foreground=TEXT, bordercolor=LINE,
                lightcolor=SURFACE, darkcolor=SURFACE, padding=(12, 6), relief="flat", focusthickness=0)
    s.map("TButton",
          background=[("disabled", PAGE), ("pressed", "#E6EBEE"), ("active", "#EEF2F4")],
          foreground=[("disabled", "#A5AFB5")],
          bordercolor=[("active", "#B9C3C9")])
    s.configure("Accent.TButton", background=VERDIGRIS, foreground="#FFFFFF", bordercolor=VERDIGRIS,
                lightcolor=VERDIGRIS, darkcolor=VERDIGRIS, font=fonts.strong)
    s.map("Accent.TButton",
          background=[("disabled", "#A9CBC6"), ("pressed", VERDIGRIS_DARK), ("active", VERDIGRIS_DARK)],
          bordercolor=[("disabled", "#A9CBC6"), ("active", VERDIGRIS_DARK)],
          lightcolor=[("active", VERDIGRIS_DARK)], darkcolor=[("active", VERDIGRIS_DARK)],
          foreground=[("disabled", "#F2F7F6")])
    s.configure("Link.TButton", background=PAGE, foreground=VERDIGRIS, bordercolor=PAGE,
                lightcolor=PAGE, darkcolor=PAGE, padding=(0, 2))
    s.map("Link.TButton", foreground=[("active", VERDIGRIS_DARK)], background=[("active", PAGE)],
          bordercolor=[("active", PAGE)])

    # Fields
    for w in ("TEntry", "TSpinbox", "TCombobox"):
        s.configure(w, fieldbackground=SURFACE, background=SURFACE, foreground=TEXT, bordercolor=LINE,
                    lightcolor=SURFACE, darkcolor=SURFACE, arrowcolor=MUTED, padding=(6, 4),
                    insertcolor=TEXT)
        s.map(w, bordercolor=[("focus", VERDIGRIS)], lightcolor=[("focus", VERDIGRIS)],
              fieldbackground=[("readonly", SURFACE)])
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.selectBackground", VERDIGRIS)
    root.option_add("*TCombobox*Listbox.font", fonts.body)

    s.configure("TCheckbutton", background=PAGE, indicatorbackground=SURFACE, indicatorforeground="#FFFFFF",
                indicatormargin=(0, 0, 8, 0), padding=(0, 3))
    s.map("TCheckbutton", indicatorbackground=[("selected", VERDIGRIS), ("active", "#EEF2F4")],
          background=[("active", PAGE)])
    s.configure("Sidebar.TCheckbutton", background=INK, foreground=INK_TEXT, indicatorbackground=INK_RAISED)
    s.map("Sidebar.TCheckbutton", background=[("active", INK)], foreground=[("active", "#FFFFFF")],
          indicatorbackground=[("selected", VERDIGRIS), ("active", INK_RAISED)])

    # Tables
    rowh = fonts.body.metrics("linespace") + 12
    s.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=TEXT,
                bordercolor=LINE, lightcolor=SURFACE, darkcolor=SURFACE, rowheight=rowh, font=fonts.body)
    s.map("Treeview", background=[("selected", VERDIGRIS_TINT)], foreground=[("selected", TEXT)])
    s.configure("Treeview.Heading", background=PAGE, foreground=MUTED, font=fonts.small, relief="flat",
                bordercolor=LINE, lightcolor=PAGE, darkcolor=PAGE, padding=(8, 6))
    s.map("Treeview.Heading", background=[("active", "#E8ECEE")])
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])   # drop the sunken border

    s.configure("Vertical.TScrollbar", background=PAGE, troughcolor=SURFACE, bordercolor=SURFACE,
                lightcolor=PAGE, darkcolor=PAGE, arrowcolor=MUTED, gripcount=0)
    s.map("Vertical.TScrollbar", background=[("active", "#E1E6E9")])
    s.configure("Horizontal.TProgressbar", background=VERDIGRIS, troughcolor="#E3E8EB",
                bordercolor="#E3E8EB", lightcolor=VERDIGRIS, darkcolor=VERDIGRIS, thickness=6)
    s.configure("TPanedwindow", background=PAGE)
    s.configure("Sash", sashthickness=8, gripcount=0, background=PAGE)
    return fonts


def draw_logo(canvas: tk.Canvas, x: int, y: int, size: int = 28) -> None:
    """A small satchel: body, flap and a brass buckle."""
    u = size / 28
    canvas.create_arc(x + 8 * u, y - 1 * u, x + 20 * u, y + 11 * u, start=0, extent=180,
                      style="arc", outline=VERDIGRIS, width=max(2, int(2.5 * u)))
    canvas.create_rectangle(x + 2 * u, y + 6 * u, x + 26 * u, y + 26 * u, fill=VERDIGRIS, outline="")
    canvas.create_polygon(x + 2 * u, y + 6 * u, x + 26 * u, y + 6 * u, x + 26 * u, y + 13 * u,
                          x + 14 * u, y + 17 * u, x + 2 * u, y + 13 * u, fill=VERDIGRIS_DARK, outline="")
    canvas.create_rectangle(x + 11 * u, y + 14 * u, x + 17 * u, y + 20 * u, fill=BRASS, outline="")


def window_icon(root: tk.Tk) -> tk.PhotoImage:
    """Same satchel as a 32px window icon, drawn pixel by pixel (no image files to ship)."""
    img = tk.PhotoImage(master=root, width=32, height=32)
    rows = []
    for py in range(32):
        row = []
        for px in range(32):
            c = None
            if 3 <= px <= 28 and 8 <= py <= 29:
                c = VERDIGRIS
                flap_bottom = 15 + (5 - abs(px - 16) * 5 // 13)
                if py <= flap_bottom:
                    c = VERDIGRIS_DARK
                if 13 <= px <= 19 and 16 <= py <= 22:
                    c = BRASS
            elif 10 <= px <= 22 and 2 <= py <= 7 and (abs(px - 16) >= 4 or py <= 3):
                c = VERDIGRIS
            row.append(c or "")
        rows.append(row)
    for py, row in enumerate(rows):
        for px, c in enumerate(row):
            if c:
                img.put(c, (px, py))
    return img


# One colour per game version. Chosen to stay clear of the colours that already carry
# meaning (verdigris = action, brass = update, rust = problem) and to keep white text
# readable on top of them.
FLAVOR_COLORS: dict[str, str] = {
    "retail": "#2A6FBF",       # blue
    "classic": "#C2343F",      # crimson: current progression Classic
    "classic_era": "#5E55BD",  # violet
    "anniversary": "#1F8AA6",  # sea blue
    "forever": "#A23FA8",      # magenta
    "titan": "#5C6E7C",        # slate
}


def flavor_color(flavor_value: str | None) -> str:
    return FLAVOR_COLORS.get(flavor_value or "", LINE)
