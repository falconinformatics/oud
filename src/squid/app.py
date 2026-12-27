"""Squid desktop app (tkinter). Runs the same engine as the library, entirely on this machine.

    python -m squid app      or      squid-app
"""
from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import pandas as pd

from . import __version__, theme as th
from .checkpoints import held_labels
from .clean import CleanOptions, clean
from .convert import convert, finalize, load_value_maps, table_label
from .erp import list_targets
from .export import csv_names, export_all, tables_to_load, write_erp_excel
from .reports import write_excel_report, write_pdf_report

PREVIEW_ROWS = 500
CHECKPOINTS = ((1, "Source check"), (2, "Conversion check"), (3, "Final check"))
SAVE_FORMATS = {"Excel workbook": "xlsx", "CSV files": "csv", "SQLite database": "db"}
# short name and import route shown on the ERP choices; other registered targets show their own label
ERP_NAMES = {"d365fo": ("Dynamics 365 F&O", "Data entities"), "bc": ("Business Central", "Configuration packages"),
             "infor": ("Infor M3", "MI programs"), "odoo": ("Odoo", "CSV import")}


def _fmt(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, float) and v.is_integer():
        return f"{v:.0f}"
    return str(v)


def _shorten(text: str, limit: int = 40) -> str:
    """Keep the start and the extension of a long file name."""
    return text if len(text) <= limit else f"{text[:limit - 12]}...{text[-9:]}"


def _files_label(paths, limit: int = 40) -> str:
    """One file by its name; several as a number and as many names as fit."""
    if len(paths) == 1:
        return _shorten(paths[0].name, limit)
    text = f"{len(paths)} files: " + ", ".join(p.name for p in paths)
    return text if len(text) <= limit else text[:limit - 3] + "..."


def _count(n: int, noun: str) -> str:
    return f"{n:,} {noun}{'' if n == 1 else 's'}"


def _records(n: int) -> str:
    return _count(n, "record") + (f", first {PREVIEW_ROWS} shown" if n > PREVIEW_ROWS else "")


class DataTable(ttk.Frame):
    """Read-only table with zebra rows and slim scrollbars."""

    def __init__(self, parent, theme: th.Theme, height: int = 6, stretch: bool = False):
        super().__init__(parent, style="Surface.TFrame")
        self.theme, self.stretch = theme, stretch
        self.tree = ttk.Treeview(self, height=height, show="headings", selectmode="browse")
        self.tree.tag_configure("odd", background=th.SUBTLE)
        self.tree.tag_configure("attention", foreground=th.WARN)
        ys = self.ys = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        xs = self.xs = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=lambda a, b: self._scroll(ys, a, b),
                            xscrollcommand=lambda a, b: self._scroll(xs, a, b))
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns", padx=(theme.px(4), 0))
        xs.grid(row=1, column=0, sticky="ew", pady=(theme.px(4), 0))
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        # keep the gutters when a scrollbar is hidden, so the table does not jump
        self.columnconfigure(1, minsize=theme.px(16))
        self.rowconfigure(1, minsize=theme.px(4 if stretch else 16))
        # fixed request: wide data must scroll inside the table, not push the layout around
        self.grid_propagate(False)
        self.configure(width=theme.px(240))
        self.set_rows(height)
        # ttk does not always report the new range after a resize, so ask once it has redrawn
        self.tree.bind("<Configure>", lambda e: self.after(60, self._refresh_bars))

    def _refresh_bars(self):
        self._scroll(self.ys, *self.tree.yview())
        self._scroll(self.xs, *self.tree.xview())

    def set_rows(self, rows: int):
        px, t = self.theme.px, self.theme
        heading = t.small_strong.metrics("linespace") + px(12)
        body = rows * (t.body.metrics("linespace") + px(9))
        self.configure(height=heading + body + px(6 if self.stretch else 18))

    @staticmethod
    def _scroll(bar, first, last):
        if float(first) <= 0 and float(last) >= 1:
            bar.grid_remove()
        else:
            bar.grid()
        bar.set(first, last)

    def clear(self):
        self.tree.delete(*self.tree.get_children())
        self.tree["columns"] = ()

    def fill(self, df: pd.DataFrame, ids=None, attention=()):
        """Show a frame. ids: row identifiers; attention: identifiers drawn in the warning colour."""
        self.clear()
        t, px = self.tree, self.theme.px
        cols = [str(c) for c in df.columns]
        t["columns"] = cols
        for i, c in enumerate(cols):
            sample = [v for v in df.iloc[:50, i] if _fmt(v)]
            numeric = bool(sample) and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in sample)
            anchor = "e" if numeric else "w"
            width = max(self.theme.small_strong.measure(c),
                        max((self.theme.body.measure(_fmt(v)) for v in sample), default=0)) + px(20)
            width = min(max(width, px(64)), px(280))
            t.heading(c, text=c, anchor=anchor)
            t.column(c, width=width, minwidth=px(48), stretch=self.stretch, anchor=anchor)
        for n, row in enumerate(df.head(PREVIEW_ROWS).itertuples(index=False)):
            iid = ids[n] if ids else str(n)
            tags = (["odd"] if n % 2 else []) + (["attention"] if iid in attention else [])
            t.insert("", "end", iid=iid, values=[_fmt(v) for v in row], tags=tags)


class ReportText(ttk.Frame):
    """Read-only text panel that lays out checkpoint results, problems first."""

    MARKS = {"PASS": ("\u2713", "good"), "WARN": ("!", "warn"), "FAIL": ("\u2715", "bad")}

    def __init__(self, parent, theme: th.Theme, height: int = 6):
        super().__init__(parent, style="Surface.TFrame")
        px = theme.px
        self.text = tk.Text(self, height=height, width=20, wrap="word", state="disabled", font=theme.small,
                            bg=th.SURFACE, fg=th.INK, bd=0, highlightthickness=0, cursor="arrow",
                            spacing1=px(2), spacing3=px(2), tabs=(px(20),))
        bar = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=lambda a, b: DataTable._scroll(bar, a, b))
        self.text.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns", padx=(px(4), 0))
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, minsize=px(16))
        self.text.tag_configure("line", lmargin2=px(20))
        self.text.tag_configure("head", font=theme.strong, spacing1=px(8))
        self.text.tag_configure("first", spacing1=0)
        self.text.tag_configure("name", font=theme.small_strong)
        self.text.tag_configure("muted", foreground=th.MUTED)
        for tag, colour in (("good", th.GOOD), ("warn", th.WARN), ("bad", th.BAD)):
            self.text.tag_configure(tag, foreground=colour, font=theme.small_strong)

    def show(self, blocks):
        """blocks: (heading, lines); a line is (status or None, name, detail)."""
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        for n, (heading, lines) in enumerate(blocks):
            if n:
                t.insert("end", "\n")
            t.insert("end", heading, ("head", "first") if not n else ("head",))
            for status, name, detail in lines:
                mark, tag = self.MARKS.get(status, ("\u2022", "muted"))
                t.insert("end", f"\n{mark}\t", ("line", tag))
                if name:
                    t.insert("end", name + ("   " if detail else ""), ("line", "name"))
                t.insert("end", detail, ("line", "muted"))
        t.configure(state="disabled")
        t.yview_moveto(0)

    @staticmethod
    def checkpoint(cp):
        order = {"FAIL": 0, "WARN": 1, "PASS": 2}
        checks = sorted(cp.checks, key=lambda c: order[c.status])
        return (f"Checkpoint {cp.number}: {cp.name} {'passed' if cp.passed else 'failed'}",
                [(c.status, c.name, c.detail) for c in checks])


class Choice(ttk.Frame):
    """A selectable tile. Works with the mouse, and with Tab plus Space or Enter."""

    def __init__(self, parent, theme: th.Theme, title: str, subtitle: str, command):
        super().__init__(parent, style="Choice.TFrame", padding=(theme.px(14), theme.px(8)), takefocus=1,
                         cursor="hand2")
        self.command = command
        self.labels = [ttk.Label(self, text=title, style="ChoiceTitle.TLabel"),
                       ttk.Label(self, text=subtitle, style="ChoiceSub.TLabel")]
        for lab in self.labels:
            lab.pack(anchor="w")
        for w in [self] + self.labels:
            w.bind("<Button-1>", self._press)
        for key in ("<space>", "<Return>"):
            self.bind(key, self._press)
        self.bind("<Enter>", lambda e: self._set("active"))
        self.bind("<Leave>", lambda e: self._set("!active"))
        self.bind("<FocusIn>", lambda e: self._set("focus"))
        self.bind("<FocusOut>", lambda e: self._set("!focus"))

    def _press(self, _evt):
        self.focus_set()
        self.command()

    def _set(self, *flags):
        for w in [self] + self.labels:
            w.state(flags)

    def select(self, on: bool):
        self._set("selected" if on else "!selected")


class SquidApp(tk.Tk):
    def __init__(self):
        th.enable_high_dpi()
        th.use_own_taskbar_icon()
        super().__init__()
        self.theme = th.Theme(self)
        px = self.px = self.theme.px
        self.title("Squid - master data for every ERP")
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(px(1360), int(screen_w * 0.94)), min(px(840), screen_h - px(90))
        self.geometry(f"{w}x{h}+{(screen_w - w) // 2}+{max(0, (screen_h - h - px(70)) // 2)}")
        self.minsize(min(px(1220), w), min(px(660), h))
        self.iconphoto(True, *self.theme.icons())

        self.clean_result = None
        self.conversion = None
        self.value_maps = None
        self.source_paths = []
        self.clean_path = None
        self.stage2_source = None
        self.busy = False
        self.short = False
        self.panes_set = False
        self.optional = []   # hidden on short windows

        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self.page = tk.StringVar(value="clean")
        self._build_sidebar()
        main = ttk.Frame(self)
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(0, weight=1)
        self.pages = {"clean": ttk.Frame(main, padding=(px(24), px(16), px(24), 0)),
                      "convert": ttk.Frame(main, padding=(px(24), px(16), px(24), 0))}
        for f in self.pages.values():
            f.grid(row=0, column=0, sticky="nsew")
        self._build_clean(self.pages["clean"])
        self._build_convert(self.pages["convert"])
        self._build_status(main)
        self.show_page("clean")
        self.bind("<Configure>", self._adapt)

    def report_callback_exception(self, exc, val, tb):
        """squid-app has no console, so an unexpected error must be shown, not lost."""
        import traceback
        traceback.print_exception(exc, val, tb)
        messagebox.showerror("Squid", f"Something went wrong:\n{val}")

    def _adapt(self, evt):
        """On a short window (small laptop screens) give the height to the tables."""
        if evt.widget is not self:
            return
        short = evt.height < self.px(760)
        if short == self.short:
            return
        self.short = short
        for w in self.optional:
            w.grid_remove() if short else w.grid()
        self.convert_report.text.configure(height=4 if short else 6)

    # ------------------------------------------------------------ frame around the pages
    def _build_sidebar(self):
        px, t = self.px, self.theme
        bar = ttk.Frame(self, style="Nav.TFrame", padding=(px(16), px(20)))
        bar.grid(row=0, column=0, sticky="ns")
        bar.columnconfigure(0, minsize=px(200))

        brand = ttk.Frame(bar, style="Nav.TFrame")
        brand.grid(sticky="w", pady=(0, px(26)))
        ttk.Label(brand, text="Squid", image=t.logo(), style="Brand.TLabel").grid(sticky="w")
        ttk.Label(brand, text="Enterprise Master Data\nQuality Toolkit", style="NavMuted.TLabel").grid(
            sticky="w", pady=(px(8), 0))

        ttk.Label(bar, text="Stages", style="NavHead.TLabel").grid(sticky="w", pady=(0, px(6)))
        self.nav_marks = {}
        for key, text in (("clean", "1   Clean"), ("convert", "2   Convert")):
            row = ttk.Frame(bar, style="Nav.TFrame")
            row.grid(sticky="ew", pady=px(2))
            row.columnconfigure(1, weight=1)
            mark = tk.Frame(row, width=px(4), bg=th.NAVY)
            mark.grid(row=0, column=0, sticky="ns", padx=(0, px(6)), pady=px(5))
            self.nav_marks[key] = mark
            ttk.Radiobutton(row, text=text, value=key, variable=self.page, style="Nav.TRadiobutton",
                            command=lambda k=key: self.show_page(k)).grid(row=0, column=1, sticky="ew")

        ttk.Label(bar, text="Checkpoints", style="NavHead.TLabel").grid(sticky="w", pady=(px(26), px(6)))
        self.cp_labels = {}
        for number, name in CHECKPOINTS:
            row = ttk.Frame(bar, style="Nav.TFrame")
            row.grid(sticky="w", pady=px(6))
            badge = ttk.Label(row, compound="center", style="Nav.TLabel", font=t.small_strong)
            badge.grid(row=0, column=0, rowspan=2, padx=(0, px(10)))
            ttk.Label(row, text=name, style="Nav.TLabel").grid(row=0, column=1, sticky="w")
            state = ttk.Label(row, style="NavMuted.TLabel")
            state.grid(row=1, column=1, sticky="w")
            self.cp_labels[number] = (badge, state)
            self.set_checkpoint(number, None)

        bar.rowconfigure(bar.grid_size()[1], weight=1)
        foot = ttk.Frame(bar, style="Nav.TFrame")
        foot.grid(row=bar.grid_size()[1] + 1, sticky="sw")
        ttk.Label(foot, text="Your data stays on this computer.", style="NavMuted.TLabel").pack(anchor="w")
        ttk.Label(foot, text=f"Version {__version__}", style="NavMuted.TLabel").pack(anchor="w")

    def set_checkpoint(self, number: int, passed, text: str = ""):
        badge, state = self.cp_labels[number]
        mark, fill = {None: (str(number), th.NAVY_LIGHT), True: ("\u2713", "#1F8A4C"),
                      False: ("\u2715", "#C9352B")}[passed]
        badge.configure(text=mark, image=self.theme.dot(26, fill))
        state.configure(text=text or {None: "Not run yet", True: "Passed", False: "Failed"}[passed])

    def _build_status(self, parent):
        px = self.px
        bar = ttk.Frame(parent, padding=(px(26), px(6), px(24), px(8)))
        bar.grid(row=1, column=0, sticky="ew")
        bar.columnconfigure(0, weight=1)
        self.status = tk.StringVar(value="Ready")
        ttk.Label(bar, textvariable=self.status, style="Status.TLabel").grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=px(160), style="Busy.Horizontal.TProgressbar")
        self.progress.grid(row=0, column=1, sticky="e")
        self.progress.grid_remove()

    def show_page(self, key: str):
        self.page.set(key)
        self.pages[key].tkraise()
        for k, f in self.pages.items():   # hidden page must not take keyboard focus
            f.grid() if k == key else f.grid_remove()
        for k, mark in self.nav_marks.items():
            mark.configure(bg=th.YELLOW if k == key else th.NAVY)

    # ------------------------------------------------------------ helpers
    def run_bg(self, label, work, done, failed=None):
        """Run work() off the UI thread, then done(result) on it. One job at a time."""
        if self.busy:
            return
        self.busy = True
        self.status.set(label + "...")
        self.config(cursor="watch")
        self.progress.grid()
        self.progress.start(12)

        def target():
            try:
                res, err = work(), None
            except Exception as e:  # shown to the user, never swallowed
                res, err = None, e
            self.after(0, lambda: finish(res, err))

        def finish(res, err):
            self.busy = False
            self.config(cursor="")
            self.progress.stop()
            self.progress.grid_remove()
            if err is not None:
                self.status.set(f"{label} did not finish")
                if failed:
                    failed()
                messagebox.showerror("Squid", str(err))
            else:
                done(res)

        threading.Thread(target=target, daemon=True).start()

    def _card(self, parent, pad=(16, 12)) -> ttk.Frame:
        return ttk.Frame(parent, style="Card.TFrame", padding=(self.px(pad[0]), self.px(pad[1])))

    def _header(self, parent, title, subtitle):
        head = ttk.Frame(parent)
        ttk.Label(head, text=title, style="Title.TLabel").grid(sticky="w")
        sub = ttk.Label(head, text=subtitle, style="Subtitle.TLabel")
        sub.grid(sticky="w")
        self.optional.append(sub)
        return head

    def _gap(self, i, n, gap=10):
        """Horizontal padding that keeps n tiles in a row exactly the same width."""
        g = self.px(gap)
        return g * i // n, g * (n - 1 - i) // n

    def _panel(self, parent, title):
        """Card with a heading and a muted caption. Returns (card, title label, caption label)."""
        card = self._card(parent)
        card.columnconfigure(1, weight=1)
        card.rowconfigure(1, weight=1)
        head = ttk.Label(card, text=title, style="Section.TLabel")
        head.grid(row=0, column=0, sticky="w", pady=(0, self.px(8)))
        caption = ttk.Label(card, style="Muted.TLabel")
        caption.grid(row=0, column=1, sticky="e", padx=(self.px(12), self.px(16)), pady=(0, self.px(8)))
        return card, head, caption

    def _button(self, parent, text, command, primary=False, **kw):
        return ttk.Button(parent, text=text, command=command, cursor="hand2",
                          style="Primary.TButton" if primary else "Secondary.TButton", **kw)

    def _empty(self, parent, title, text, button=None, command=None):
        """Centred message for a page area that has nothing to show yet."""
        card = self._card(parent)
        box = ttk.Frame(card, style="Surface.TFrame")
        box.place(relx=0.5, rely=0.46, anchor="center")
        ttk.Label(box, text=title, style="Hero.TLabel").pack()
        ttk.Label(box, text=text, style="Body.TLabel", foreground=th.MUTED, justify="center",
                  wraplength=self.px(520)).pack(pady=(self.px(8), self.px(18)))
        if button:
            self._button(box, button, command, primary=True).pack()
        return card

    # ------------------------------------------------------------ Stage 1
    def _build_clean(self, page):
        px, t = self.px, self.theme
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)
        self._header(page, "Clean your master data",
                     "Standardise, remove duplicates and validate before anything reaches the ERP."
                     ).grid(row=0, sticky="w", pady=(0, px(12)))

        top = self._card(page)
        top.grid(row=1, sticky="ew")
        top.columnconfigure(1, weight=1)
        pick = ttk.Frame(top, style="Surface.TFrame")
        pick.grid(row=0, column=0)
        self._button(pick, "Choose files", self.pick_source).grid(row=0, column=0)
        self.btn_add = self._button(pick, "Add more", lambda: self.pick_source(add=True), state="disabled")
        self.btn_add.grid(row=0, column=1, padx=(px(8), 0))
        self.src_label = ttk.Label(top, text="No file chosen", style="Muted.TLabel")
        self.src_label.grid(row=0, column=1, sticky="w", padx=px(12))
        ttk.Label(top, text="Home country", style="Body.TLabel").grid(row=0, column=2)
        self.home = ttk.Entry(top, width=5, font=t.body)
        self.home.grid(row=0, column=3, padx=(px(8), px(6)))
        ttk.Label(top, text="2-letter code, e.g. PK", style="Muted.TLabel").grid(row=0, column=4, padx=(0, px(16)))
        self.btn_clean = self._button(top, "Clean data", self.do_clean, primary=True, state="disabled")
        self.btn_clean.grid(row=0, column=5)

        self.clean_empty = self._empty(
            page, "Start with your legacy master data",
            "Choose one or more Excel, CSV or SQLite files holding customers, vendors, items, products or a chart of accounts. "
            "Squid recognises column names from SAP, Oracle, Odoo, Infor M3 and Dynamics.",
            "Choose files", self.pick_source)
        self.clean_empty.grid(row=2, sticky="nsew", pady=(px(12), 0))

        body = self.clean_body = ttk.Frame(page)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(2, weight=1)
        tiles = ttk.Frame(body)
        tiles.grid(row=0, sticky="ew", pady=(px(12), 0))
        self.optional.append(tiles)
        self.tiles = {}
        for i, (key, label) in enumerate((("source", "Source rows"), ("clean", "Clean records"),
                                          ("held", "Held back"), ("dups", "Duplicates resolved"),
                                          ("ready", "Ready to load"))):
            tiles.columnconfigure(i, weight=1, uniform="tile")
            card = self._card(tiles, (16, 8))
            card.grid(row=0, column=i, sticky="nsew", padx=self._gap(i, 5))
            ttk.Label(card, text=label, style="Muted.TLabel").pack(anchor="w")
            number = ttk.Label(card, style="Number.TLabel")
            number.pack(anchor="w")
            note = ttk.Label(card, style="Muted.TLabel")
            note.pack(anchor="w")
            self.tiles[key] = (number, note)

        card, _, cap = self._panel(body, "Results by entity")
        cap.configure(text="Select a row to see its records and checks")
        card.grid(row=1, sticky="ew", pady=(px(12), 0))
        self.summary = DataTable(card, t, height=5, stretch=True)
        self.summary.grid(row=1, column=0, columnspan=2, sticky="nsew")
        self.summary_tree = self.summary.tree
        self.summary_tree.bind("<<TreeviewSelect>>", self.show_entity_preview)

        panes = ttk.PanedWindow(body, orient="horizontal")
        panes.grid(row=2, sticky="nsew", pady=(px(12), 0))
        left, self.preview_title, self.preview_caption = self._panel(panes, "Clean records")
        self.clean_table = DataTable(left, t, height=3)
        self.clean_table.grid(row=1, column=0, columnspan=2, sticky="nsew")
        right, _, self.checks_caption = self._panel(panes, "Checks")
        self.clean_report = ReportText(right, t, height=3)
        self.clean_report.grid(row=1, column=0, columnspan=2, sticky="nsew")
        panes.add(left, weight=3)
        panes.add(right, weight=2)

        foot = self._card(page, (16, 10))
        foot.grid(row=3, sticky="ew", pady=(px(12), 0))
        foot.columnconfigure(3, weight=1)
        ttk.Label(foot, text="Save as", style="Body.TLabel").grid(row=0, column=0)
        self.out_fmt = ttk.Combobox(foot, values=list(SAVE_FORMATS), width=16, state="readonly", font=t.body)
        self.out_fmt.set("Excel workbook")
        self.out_fmt.bind("<<ComboboxSelected>>", lambda e: self.out_fmt.selection_clear())
        self.out_fmt.grid(row=0, column=1, padx=px(8))
        self.btn_save_clean = self._button(foot, "Save clean dataset", self.save_clean, state="disabled")
        self.btn_save_clean.grid(row=0, column=2)
        self.btn_to_stage2 = self._button(foot, "Continue to Convert", self.to_stage2, primary=True, state="disabled")
        self.btn_to_stage2.grid(row=0, column=4)

    def pick_source(self, add=False):
        """Choose the source files; ``add`` keeps those already chosen, for files in another folder."""
        if self.busy:
            return
        picked = filedialog.askopenfilenames(title="Add master data" if add else "Choose master data", filetypes=[
            ("Master data", "*.xlsx *.xlsm *.xls *.csv *.txt *.db *.sqlite *.sqlite3"), ("All files", "*.*")])
        if picked:
            before = self.source_paths if add else []
            self.source_paths = list(dict.fromkeys([*before, *(Path(p).resolve() for p in picked)]))
            self.src_label.configure(text=_files_label(self.source_paths), style="Field.TLabel")
            self.btn_clean.configure(state="normal")
            self.btn_add.configure(state="normal")
            self._reset_clean()
            self.status.set("File chosen. Select Clean data to start." if len(self.source_paths) == 1 else
                            f"{_files_label(self.source_paths, 110)}. Select Clean data to start.")

    def _reset_clean(self):
        """Results on screen always belong to the file named above them."""
        self.clean_body.grid_remove()
        self.clean_empty.grid()
        self.btn_save_clean.configure(state="disabled")
        self.btn_to_stage2.configure(state="disabled")
        self.set_checkpoint(1, None)

    def do_clean(self):
        home = self.home.get().strip().upper() or None
        self.run_bg("Cleaning", lambda: clean(self.source_paths, CleanOptions(home_country=home)), self.after_clean,
                    self._reset_clean)

    def after_clean(self, res):
        self.clean_result = res
        rows, attention = [], []
        for e, t in res.tables.items():
            m, ready = t.manifest, t.readiness["ready"]
            if not ready:
                attention.append(e)
            rows.append({"Entity": t.schema.label, "Source table": t.source_name, "Source rows": m["raw_rows"],
                         "Clean": m["clean_rows"], "Held back": m["rejected_rows"], "Merged": m["merged_rows"],
                         "Duplicates": m["exact_duplicates_removed"],
                         "Quality score": f"{t.score_before['overall']} \u2192 {t.score_after['overall']} "
                                          f"({t.score_after['grade']})",
                         "Checkpoint 1": "\u2713 Passed" if t.passed else "\u2715 Failed",
                         "Ready": "\u2713 Yes" if ready else "! Review"})
        self._fill_tiles(res, len(attention))
        self.summary.fill(pd.DataFrame(rows), ids=list(res.tables), attention=attention)
        self.summary.set_rows(min(max(len(rows), 2), 6))
        self.clean_empty.grid_remove()
        self.clean_body.grid(row=2, column=0, sticky="nsew")
        held = res.held_back
        self.set_checkpoint(1, res.passed, self._partly(res.tables, held))
        state = "normal" if res.usable else "disabled"
        self.btn_save_clean.configure(state=state)
        self.btn_to_stage2.configure(state=state)
        if res.tables:
            self.status.set("Cleaning finished." if res.passed else
                            f"Held back: {', '.join(held_labels(held))}. You can continue with the rest." if res.usable
                            else "Checkpoint 1 failed. Fix the source data and clean again.")
            self.summary_tree.selection_set(next((e for e, t in res.tables.items() if not t.passed),
                                                 next(iter(res.tables))))
        else:
            self.status.set("No master data was recognised in the chosen files.")
            self.clean_table.clear()
            self.preview_title.configure(text="Clean records")
            self.preview_caption.configure(text="")
            self.checks_caption.configure(text="")
            self.clean_report.show([("No table was recognised", self._skipped(res))])

    @staticmethod
    def _partly(tables, held) -> str:
        """'2 of 5 held back' when only some tables failed; otherwise the badge's usual text."""
        return f"{len(held)} of {len(tables)} held back" if 0 < len(held) < len(tables) else ""

    @staticmethod
    def _skipped(res):
        return [("WARN", f"Skipped {name}", str(why)) for name, why in res.skipped.items()]

    def _fill_tiles(self, res, not_ready):
        tables = list(res.tables.values())

        def total(key):
            return sum(int(t.manifest[key]) for t in tables)
        merged, removed, held = total("merged_rows"), total("exact_duplicates_removed"), total("rejected_rows")
        values = {"source": (f"{total('raw_rows'):,}", f"in {_count(len(tables), 'table')}"),
                  "clean": (f"{total('clean_rows'):,}", "valid and unique"),
                  "held": (f"{held:,}", "to fix at source" if held else "nothing to fix"),
                  "dups": (f"{merged + removed:,}", f"{merged:,} merged, {removed:,} removed"),
                  "ready": (f"{len(tables) - not_ready} of {len(tables)}",
                            f"{_count(not_ready, 'entity') if not_ready == 1 else f'{not_ready} entities'} to review"
                            if not_ready else "all entities")}
        for key, (number, note) in self.tiles.items():
            number.configure(text=values[key][0])
            note.configure(text=values[key][1])

    def show_entity_preview(self, _evt=None):
        sel = self.summary_tree.selection()
        t = self.clean_result.tables.get(sel[0]) if sel and self.clean_result else None
        if t is None:
            return
        self.clean_table.fill(t.output_frame(lineage=False))
        self.preview_title.configure(text=f"Clean records: {t.checkpoint1.entity}")
        self.preview_caption.configure(text=_records(len(t.clean)))
        self.checks_caption.configure(text=t.schema.label)
        ready = t.readiness
        lines = [("WARN", "", r) for r in ready["reasons"]] + [(None, "", n) for n in ready["notes"]]
        blocks = [("Ready to load" if ready["ready"] else "Review before loading", lines),
                  ReportText.checkpoint(t.checkpoint1)]
        if self.clean_result.skipped:
            blocks.append(("Tables not used", self._skipped(self.clean_result)))
        self.clean_report.show(blocks)

    def save_clean(self):
        if self.busy:
            return
        fmt = SAVE_FORMATS[self.out_fmt.get()]
        if fmt == "csv":
            p = filedialog.askdirectory(title="Folder for the clean CSV files")
            p = Path(p) / "clean_dataset" if p else None
        else:
            ext = ".xlsx" if fmt == "xlsx" else ".db"
            p = filedialog.asksaveasfilename(title="Save clean dataset", defaultextension=ext,
                                             initialfile=f"clean_dataset{ext}",
                                             filetypes=[("Excel" if fmt == "xlsx" else "Database", f"*{ext}")])
            p = Path(p) if p else None
        if not p:
            return
        res = self.clean_result

        def saved(files):
            self.clean_path = files[0]
            self.status.set(f"Saved {_count(len(files), 'file')} to {Path(files[0]).parent}")
            messagebox.showinfo("Squid", "Clean dataset saved:\n" + "\n".join(str(f) for f in files)
                                + self._not_included(res.held_back))
        self.run_bg("Saving", lambda: res.save(p, fmt, only_passed=True), saved)

    @staticmethod
    def _not_included(held) -> str:
        return f"\n\nHeld back, not included:\n{chr(10).join(held_labels(held))}" if held else ""

    def to_stage2(self):
        if self.busy:
            return
        self._set_dataset(self.clean_result, "From stage 1: " + _files_label(self.source_paths, 32))
        self.show_page("convert")

    # ------------------------------------------------------------ Stage 2
    def _build_convert(self, page):
        px, t = self.px, self.theme
        page.columnconfigure(0, weight=1)
        page.rowconfigure(3, weight=1)
        self._header(page, "Convert for your ERP",
                     "Choose the target system, compare both sides, then download files that are ready to import."
                     ).grid(row=0, sticky="w", pady=(0, px(12)))

        top = self._card(page)
        top.grid(row=1, sticky="ew")
        top.columnconfigure(1, weight=1)
        self._button(top, "Load clean dataset", self.load_clean).grid(row=0, column=0)
        self.loaded_label = ttk.Label(top, text="No dataset loaded", style="Muted.TLabel")
        self.loaded_label.grid(row=0, column=1, sticky="w", padx=px(12))
        ttk.Label(top, text="Company currency", style="Body.TLabel").grid(row=0, column=2)
        self.currency = tk.StringVar()
        ttk.Entry(top, width=5, font=t.body, textvariable=self.currency).grid(row=0, column=3, padx=(px(8), px(6)))
        ttk.Label(top, text="e.g. PKR", style="Muted.TLabel").grid(row=0, column=4)
        self.currency.trace_add("write", lambda *_: self.on_currency())
        self.map_label = ttk.Label(top, text="Optional: your codes to the ERP's", style="Muted.TLabel")
        self.map_label.grid(row=0, column=5, padx=(px(20), px(12)))
        self._button(top, "Load value map", self.load_map).grid(row=0, column=6)

        self.target = tk.StringVar(value="")
        erps = ttk.Frame(page)
        erps.grid(row=2, sticky="ew", pady=px(12))
        self.choices = {}
        for i, (code, label) in enumerate(list_targets()):
            title, route = ERP_NAMES.get(code, (label, "Added target"))
            erps.columnconfigure(i % 4, weight=1, uniform="erp")
            choice = Choice(erps, t, title, route, lambda c=code: self.choose_target(c))
            choice.grid(row=i // 4, column=i % 4, sticky="nsew", padx=self._gap(i % 4, 4),
                        pady=(0 if i < 4 else px(10), 0))
            self.choices[code] = choice

        self.convert_empty = self._empty(
            page, "Your master data, into which ERP?",
            "Load a clean dataset, or continue from stage 1, then choose a system above. "
            "Your records and the ERP version will appear side by side.")
        self.convert_empty.grid(row=3, sticky="nsew")

        body = self.convert_body = ttk.Frame(page)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)
        self.entity = tk.StringVar()
        bar = ttk.Frame(body)
        bar.grid(row=0, sticky="w", pady=(0, px(10)))
        self.held_label = ttk.Label(bar, style="Subtitle.TLabel", foreground=th.BAD, wraplength=px(1000))
        self.held_label.grid(row=0, sticky="w", pady=(0, px(6)))
        self.entity_bar = ttk.Frame(bar)
        self.entity_bar.grid(row=1, sticky="w")

        panes = self.convert_panes = ttk.PanedWindow(body, orient="horizontal")
        panes.grid(row=1, sticky="nsew")
        left, self.left_title, self.left_caption = self._panel(panes, "Your clean data")
        self.left_table = DataTable(left, t, height=4)
        right, self.right_title, self.right_caption = self._panel(panes, "ERP format")
        self.right_table = DataTable(right, t, height=4)
        for card, table in ((left, self.left_table), (right, self.right_table)):
            table.grid(row=1, column=0, columnspan=2, sticky="nsew")
            panes.add(card, weight=1)
        self._link_selection()

        card, _, self.convert_caption = self._panel(body, "Checks")
        card.grid(row=2, sticky="ew", pady=(px(12), 0))
        self.convert_report = ReportText(card, t, height=6)
        self.convert_report.grid(row=1, column=0, columnspan=2, sticky="nsew")

        foot = self._card(page, (16, 10))
        foot.grid(row=4, sticky="ew", pady=(px(12), 0))
        foot.columnconfigure(1, weight=1)
        self.btn_finish = self._button(foot, "Finish migration", self.do_finish, primary=True,
                                       state="disabled")
        self.btn_finish.grid(row=0, column=0)
        ttk.Label(foot, text="Download", style="Body.TLabel").grid(row=0, column=1, sticky="e", padx=(0, px(4)))
        self.dl_buttons = []
        for i, (text, fn) in enumerate((("ERP Excel", self.dl_erp_excel), ("CSV files", self.dl_csv),
                                        ("Report PDF", self.dl_pdf), ("Report Excel", self.dl_xlsx),
                                        ("Everything", self.dl_all))):
            b = self._button(foot, text, fn, state="disabled")
            b.grid(row=0, column=i + 2, padx=(px(6), 0))
            self.dl_buttons.append(b)
        self.btn_dl_all = self.dl_buttons[-1]

    def _link_selection(self):
        """Selecting a row on one side selects the same record on the other."""
        def link(src, dst):
            def on_select(_e):
                sel = src.selection()
                if sel and dst.exists(sel[0]) and dst.selection() != sel:
                    dst.selection_set(sel)
                    dst.see(sel[0])
            src.bind("<<TreeviewSelect>>", on_select)
        link(self.left_table.tree, self.right_table.tree)
        link(self.right_table.tree, self.left_table.tree)

    def _set_dataset(self, source, label):
        self.stage2_source = source
        self.loaded_label.configure(text=label, style="Field.TLabel")
        self._reset_conversion()
        self.status.set("Dataset loaded. Choose the ERP to convert for.")
        self.on_target()

    def load_clean(self):
        if self.busy:
            return
        picked = [Path(p) for p in filedialog.askopenfilenames(title="Load clean dataset", filetypes=[
            ("Clean dataset", "*.xlsx *.csv *.db *.sqlite"), ("All files", "*.*")])]
        if picked:
            self._set_dataset(picked, _files_label(picked))

    def load_map(self):
        if self.busy:
            return
        p = filedialog.askopenfilename(title="Value map (entity, target_field, source_value, target_value)",
                                       filetypes=[("CSV or Excel", "*.csv *.xlsx")])
        if not p:
            return
        try:
            self.value_maps = load_value_maps(p)
        except Exception as e:
            messagebox.showerror("Squid", str(e))
            return
        self.map_label.configure(text=_shorten(Path(p).name), style="Field.TLabel")
        self.on_target()

    def choose_target(self, code):
        if self.busy:
            return
        self.target.set(code)
        for c, choice in self.choices.items():
            choice.select(c == code)
        if self.stage2_source is None:
            self.status.set("Now load a clean dataset, or continue from stage 1.")
        self.on_target()

    def _reset_conversion(self):
        self.conversion = None
        self.convert_body.grid_remove()
        self.convert_empty.grid()
        self.set_checkpoint(2, None)
        self.set_checkpoint(3, None)
        self.btn_finish.configure(state="disabled")
        self._enable_downloads(False)

    def _enable_downloads(self, on):
        for b in self.dl_buttons:
            b.configure(state="normal" if on else "disabled")
        # once migrated, downloading is the next step, so it takes over as the main button
        self.btn_dl_all.configure(style="Primary.TButton" if on else "Secondary.TButton")
        self.btn_finish.configure(style="Secondary.TButton" if on else "Primary.TButton")

    def on_target(self):
        if self.busy or self.stage2_source is None or not self.target.get():
            return
        src, tgt, maps, cur = self.stage2_source, self.target.get(), self.value_maps, self._currency()
        self.run_bg("Converting", lambda: convert(src, tgt, value_maps=maps, company_currency=cur),
                    self.after_convert, self._reset_conversion)

    def _currency(self):
        return self.currency.get().strip().upper()

    def on_currency(self):
        """Convert again once a full currency code is typed; never leave a result made with another one."""
        if self.busy:
            self.after(150, self.on_currency)
        elif self.stage2_source is not None and self.target.get():
            if len(self._currency()) in (0, 3):
                self.on_target()
            else:
                self._reset_conversion()

    def after_convert(self, conv):
        self.conversion = conv
        failed = {k: t for k, t in conv.tables.items() if not t.checkpoint2.passed}
        self.set_checkpoint(2, not failed, self._partly(conv.tables, failed))
        self.set_checkpoint(3, None)
        self._show_held(conv)
        self.btn_finish.configure(state="normal" if conv.ready else "disabled")
        self._enable_downloads(False)
        for w in self.entity_bar.winfo_children():
            w.destroy()
        for i, (key, t) in enumerate(conv.tables.items()):
            mark = "\u2713" if t.checkpoint2.passed else "\u2715"
            ttk.Radiobutton(self.entity_bar, text=f"{mark}  {_shorten(table_label(t, conv.tables), 36)}", value=key, variable=self.entity,
                            style="Tab.TRadiobutton", command=self.show_windows, cursor="hand2"
                            ).grid(row=i // 5, column=i % 5, sticky="w", padx=(0, self.px(6)), pady=(0, self.px(4)))
        if failed:
            self.entity.set(next(iter(failed)))
        elif self.entity.get() not in conv.tables:
            self.entity.set(next(iter(conv.tables), ""))
        self.convert_empty.grid_remove()
        self.convert_body.grid(row=3, column=0, sticky="nsew")
        self.show_windows()
        if not self.panes_set and self.page.get() == "convert":   # start with two equal halves
            self.update_idletasks()
            self.convert_panes.sashpos(0, (self.convert_panes.winfo_width() - self.px(12)) // 2)
            self.panes_set = True
        self.status.set(f"Converted for {conv.target.label}. Review, then finish." if conv.passed else
                        f"{len(conv.ready)} of {len(conv.tables) + len(conv.not_converted)} tables can be finished. "
                        "The others are held back." if conv.ready else
                        "Checkpoint 2 failed. Load a value map or correct the clean dataset.")

    def _show_held(self, conv):
        """Name the tables that will not reach the ERP, above the tabs, for as long as it is true."""
        held = conv.held_back
        self.held_label.configure(text=f"Held back, not in the ERP files: {', '.join(held_labels(held))}")
        self.held_label.grid() if held else self.held_label.grid_remove()

    def show_windows(self):
        conv = self.conversion
        t = conv.tables.get(self.entity.get()) if conv else None
        if t is None:
            return
        have = [c for c in t.source.columns if not str(c).startswith("_squid")]
        cols = [c for c in t.schema.field_names if c in have]
        self.left_table.fill(t.source[cols + [c for c in have if c not in cols]])
        self.right_table.fill(t.output)
        self.left_caption.configure(text=_records(len(t.source)))
        erp = ERP_NAMES.get(conv.target.code, (conv.target.label,))[0]
        self.right_title.configure(text=f"{erp}: {t.target_entity.target_name}")
        self.right_caption.configure(text=_records(len(t.output)))
        self._show_checks(t)

    def _show_checks(self, t):
        conv = self.conversion
        blocks = [ReportText.checkpoint(cp) for cp in (t.checkpoint3, t.checkpoint2) if cp]
        if t.notes:
            blocks.append(("Notes", [(None, "", n) for n in t.notes]))
        self.convert_report.show(blocks)
        if t.checkpoint3 and t.checkpoint3.passed:
            text = f"Migrated {conv.migrated_at.replace('T', ' ')}, fingerprint {conv.fingerprint[:16]}"
        elif not t.checkpoint2.passed:
            text = "Held back. To fix this, load a value map or correct the clean dataset"
        else:
            text = f"{t.schema.label} to {conv.target.label}"
        self.convert_caption.configure(text=text, foreground="" if t.checkpoint2.passed else th.BAD)

    def do_finish(self):
        conv = self.conversion
        self.run_bg("Running the final check", lambda: finalize(conv), self.after_finish)

    def after_finish(self, conv):
        ok = bool(conv.ready)
        failed = [k for k, t in conv.tables.items() if t.checkpoint3 and not t.checkpoint3.passed]
        self.set_checkpoint(3, not failed, "Passed, migrated" if conv.migrated else
                            f"{len(conv.ready)} of {len(conv.tables) + len(conv.not_converted)} migrated" if ok else "")
        self._show_held(conv)
        if failed:
            self.entity.set(failed[0])
        elif conv.ready and self.entity.get() not in conv.ready:
            self.entity.set(next(iter(conv.ready)))
        self.show_windows()
        self._enable_downloads(ok)
        self.btn_finish.configure(state="disabled" if ok else "normal")
        self.status.set("Master data marked as migrated. Download your files." if conv.migrated else
                        f"{len(conv.ready)} of {len(conv.tables) + len(conv.not_converted)} tables migrated. "
                        "Download them; the others are held back." if ok
                        else "Checkpoint 3 failed: totals or counts do not reconcile.")

    # downloads
    def _clean_for_report(self):
        return self.clean_result if self.stage2_source is self.clean_result else None

    def _ask_dir(self):
        d = None if self.busy else filedialog.askdirectory(title="Download to folder")
        return Path(d) if d else None

    def _ask_file(self, name, kind):
        ext = Path(name).suffix
        p = None if self.busy else filedialog.asksaveasfilename(
            title="Download", defaultextension=ext, initialfile=name, filetypes=[(kind, f"*{ext}")])
        return Path(p) if p else None

    def _download(self, work, where):
        self.run_bg("Saving", work, lambda _res: self.status.set(f"Saved {where}"))

    def dl_all(self):
        d = self._ask_dir()
        if d:
            conv, cleaned = self.conversion, self._clean_for_report()

            def saved(res):
                self.status.set(f"Saved {len(res['files'])} files to {d}")
                messagebox.showinfo("Squid", f"Saved {len(res['files'])} files and archive:\n{res['archive']}"
                                    + self._not_included(conv.held_back))
            self.run_bg("Saving", lambda: export_all(conv, d, clean=cleaned), saved)

    def dl_erp_excel(self):
        conv = self.conversion
        p = self._ask_file(f"{conv.target.code}_import.xlsx", "Excel")
        if p:
            self._download(lambda: write_erp_excel(conv, p), p)

    def dl_pdf(self):
        conv, cleaned = self.conversion, self._clean_for_report()
        p = self._ask_file("validation_report.pdf", "PDF")
        if p:
            self._download(lambda: write_pdf_report(p, cleaned, conv), p)

    def dl_xlsx(self):
        conv, cleaned = self.conversion, self._clean_for_report()
        p = self._ask_file("validation_report.xlsx", "Excel")
        if p:
            self._download(lambda: write_excel_report(p, cleaned, conv), p)

    def dl_csv(self):
        d, conv = self._ask_dir(), self.conversion
        if d:
            def work():
                names = csv_names(conv)
                for e, t in tables_to_load(conv).items():
                    t.output.to_csv(d / names[e], index=False, encoding="utf-8-sig")
            self._download(work, f"CSV files to {d}")


def main():
    SquidApp().mainloop()


if __name__ == "__main__":
    main()
