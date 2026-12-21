"""Squid desktop app (tkinter). Runs the same engine as the library, entirely on this machine.

    python -m squid app      or      squid-app
"""
from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import pandas as pd

from . import __version__
from .clean import CleanOptions, clean
from .convert import convert, finalize, load_value_maps
from .erp import list_targets
from .export import export_all, write_erp_excel
from .reports import write_excel_report, write_pdf_report

PREVIEW_ROWS = 500


def _fmt(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, float) and v.is_integer():
        return f"{v:.0f}"
    return str(v)


def fill_tree(tree: ttk.Treeview, df: pd.DataFrame) -> None:
    tree.delete(*tree.get_children())
    cols = [str(c) for c in df.columns]
    tree["columns"] = cols
    tree["show"] = "headings"
    for c in cols:
        tree.heading(c, text=c)
        width = max([len(c)] + [len(_fmt(v)) for v in df[c].head(50)]) * 7 + 16
        tree.column(c, width=min(max(width, 60), 260), stretch=False)
    for _, r in df.head(PREVIEW_ROWS).iterrows():
        tree.insert("", "end", values=[_fmt(v) for v in r])


def scrolled_tree(parent) -> ttk.Treeview:
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame)
    ys = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    xs = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
    tree.grid(row=0, column=0, sticky="nsew")
    ys.grid(row=0, column=1, sticky="ns")
    xs.grid(row=1, column=0, sticky="ew")
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    tree.frame = frame
    return tree


class SquidApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Squid {__version__} - master data for every ERP")
        self.geometry("1280x800")
        self.minsize(980, 640)
        self.clean_result = None
        self.conversion = None
        self.value_maps = None
        self.source_path = None
        self.clean_path = None

        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Status.TLabel", font=("Segoe UI", 10, "bold"))

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=8, pady=8)
        self.tab_clean = ttk.Frame(self.nb, padding=8)
        self.tab_convert = ttk.Frame(self.nb, padding=8)
        self.nb.add(self.tab_clean, text="  Stage 1 - Clean  ")
        self.nb.add(self.tab_convert, text="  Stage 2 - Convert  ")
        self._build_clean()
        self._build_convert()
        self.status = tk.StringVar(value="Your data stays on this machine.")
        ttk.Label(self, textvariable=self.status, anchor="w").pack(fill="x", padx=10, pady=(0, 6))

    # ------------------------------------------------------------ helpers
    def run_bg(self, label, work, done):
        """Run work() off the UI thread, then done(result) on it."""
        self.status.set(label + "...")
        self.config(cursor="watch")

        def target():
            try:
                res, err = work(), None
            except Exception as e:  # shown to the user, never swallowed
                res, err = None, e
            self.after(0, lambda: finish(res, err))

        def finish(res, err):
            self.config(cursor="")
            if err is not None:
                self.status.set("Error")
                messagebox.showerror("Squid", str(err))
            else:
                done(res)

        threading.Thread(target=target, daemon=True).start()

    @staticmethod
    def set_text(widget: tk.Text, text: str):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", text)
        for tag, word, color in (("pass", "[PASS]", "#1e7b34"), ("fail", "[FAIL]", "#b3261e"),
                                 ("warn", "[WARN]", "#9a6700")):
            widget.tag_configure(tag, foreground=color)
            start = "1.0"
            while True:
                pos = widget.search(word, start, "end")
                if not pos:
                    break
                widget.tag_add(tag, pos, f"{pos}+{len(word)}c")
                start = f"{pos}+1c"
        widget.configure(state="disabled")

    # ------------------------------------------------------------ Stage 1
    def _build_clean(self):
        t = self.tab_clean
        top = ttk.Frame(t)
        top.pack(fill="x")
        ttk.Button(top, text="1. Upload master data...", command=self.pick_source).pack(side="left")
        self.src_label = ttk.Label(top, text="Excel, CSV or database file", width=60)
        self.src_label.pack(side="left", padx=8)
        ttk.Label(top, text="Home country (ISO-2):").pack(side="left")
        self.home = ttk.Entry(top, width=5)
        self.home.pack(side="left", padx=4)
        self.btn_clean = ttk.Button(top, text="2. Clean", command=self.do_clean, state="disabled")
        self.btn_clean.pack(side="left", padx=8)

        self.cp1_status = ttk.Label(t, text="Checkpoint 1: not run", style="Status.TLabel")
        self.cp1_status.pack(anchor="w", pady=(10, 4))
        self.summary_tree = scrolled_tree(t)
        self.summary_tree.frame.pack(fill="x")
        self.summary_tree.configure(height=6)
        self.summary_tree.bind("<<TreeviewSelect>>", self.show_entity_preview)

        panes = ttk.PanedWindow(t, orient="horizontal")
        panes.pack(fill="both", expand=True, pady=6)
        left = ttk.Labelframe(panes, text="Checkpoint details", padding=4)
        self.cp1_text = tk.Text(left, wrap="word", font=("Consolas", 9), state="disabled")
        self.cp1_text.pack(fill="both", expand=True)
        right = ttk.Labelframe(panes, text="Clean data preview (select an entity above)", padding=4)
        self.clean_tree = scrolled_tree(right)
        self.clean_tree.frame.pack(fill="both", expand=True)
        panes.add(left, weight=1)
        panes.add(right, weight=2)

        bottom = ttk.Frame(t)
        bottom.pack(fill="x")
        ttk.Label(bottom, text="Output format:").pack(side="left")
        self.out_fmt = ttk.Combobox(bottom, values=["xlsx", "csv", "db"], width=6, state="readonly")
        self.out_fmt.set("xlsx")
        self.out_fmt.pack(side="left", padx=4)
        self.btn_save_clean = ttk.Button(bottom, text="3. Save clean dataset...", command=self.save_clean,
                                         state="disabled")
        self.btn_save_clean.pack(side="left", padx=8)
        self.btn_to_stage2 = ttk.Button(bottom, text="Continue to Stage 2 ->", command=self.to_stage2,
                                        state="disabled")
        self.btn_to_stage2.pack(side="right")

    def pick_source(self):
        p = filedialog.askopenfilename(title="Upload master data", filetypes=[
            ("Master data", "*.xlsx *.xlsm *.xls *.csv *.txt *.db *.sqlite *.sqlite3"), ("All files", "*.*")])
        if p:
            self.source_path = Path(p)
            self.src_label.configure(text=self.source_path.name)
            self.btn_clean.configure(state="normal")

    def do_clean(self):
        home = self.home.get().strip().upper() or None
        self.run_bg("Cleaning", lambda: clean(self.source_path, CleanOptions(home_country=home)), self.after_clean)

    def after_clean(self, res):
        self.clean_result = res
        rows = []
        for e, t in res.tables.items():
            m = t.manifest
            rows.append({"entity": e, "source table": t.source_name, "source rows": m["raw_rows"],
                         "clean": m["clean_rows"], "held back": m["rejected_rows"], "merged": m["merged_rows"],
                         "duplicates removed": m["exact_duplicates_removed"],
                         "score": f"{t.score_before['overall']} -> {t.score_after['overall']} ({t.score_after['grade']})",
                         "checkpoint 1": "PASSED" if t.passed else "FAILED",
                         "ready": "YES" if t.readiness["ready"] else "NO"})
        fill_tree(self.summary_tree, pd.DataFrame(rows))
        text = res.summary()
        for e, t in res.tables.items():
            if t.readiness["reasons"] or t.readiness["notes"]:
                text += f"\n\nReadiness - {t.schema.label}:\n  " + "\n  ".join(t.readiness["reasons"] + t.readiness["notes"])
        self.set_text(self.cp1_text, text)
        ok = res.passed
        self.cp1_status.configure(text=f"Checkpoint 1: {'PASSED' if ok else 'FAILED'}",
                                  foreground="#1e7b34" if ok else "#b3261e")
        state = "normal" if ok else "disabled"
        self.btn_save_clean.configure(state=state)
        self.btn_to_stage2.configure(state=state)
        self.status.set("Clean finished." if ok else "Checkpoint 1 failed: fix the source data and clean again.")
        if res.tables:
            first = next(iter(res.tables))
            self.summary_tree.selection_set(self.summary_tree.get_children()[0])
            fill_tree(self.clean_tree, res.tables[first].output_frame(lineage=False))

    def show_entity_preview(self, _evt=None):
        sel = self.summary_tree.selection()
        if not sel or not self.clean_result:
            return
        entity = self.summary_tree.item(sel[0], "values")[0]
        t = self.clean_result.tables.get(entity)
        if t is not None:
            fill_tree(self.clean_tree, t.output_frame(lineage=False))

    def save_clean(self):
        fmt = self.out_fmt.get()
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
        files = self.clean_result.save(p, fmt)
        self.clean_path = files[0]
        self.status.set(f"Saved {len(files)} file(s) to {Path(files[0]).parent}")
        messagebox.showinfo("Squid", "Clean dataset saved:\n" + "\n".join(str(f) for f in files))

    def to_stage2(self):
        self.loaded_label.configure(text="Clean dataset from Stage 1 (in memory)")
        self.stage2_source = self.clean_result
        self.nb.select(self.tab_convert)
        self.on_target()

    # ------------------------------------------------------------ Stage 2
    def _build_convert(self):
        t = self.tab_convert
        self.stage2_source = None
        top = ttk.Frame(t)
        top.pack(fill="x")
        ttk.Button(top, text="1. Load clean dataset...", command=self.load_clean).pack(side="left")
        self.loaded_label = ttk.Label(top, text="no dataset loaded", width=50)
        self.loaded_label.pack(side="left", padx=8)
        ttk.Button(top, text="Load value map (optional)...", command=self.load_map).pack(side="left")
        self.map_label = ttk.Label(top, text="")
        self.map_label.pack(side="left", padx=6)

        q = ttk.Labelframe(t, text="2. Your master data into which ERP system?", padding=6)
        q.pack(fill="x", pady=8)
        self.target = tk.StringVar(value="")
        for code, label in list_targets():
            ttk.Radiobutton(q, text=label, value=code, variable=self.target,
                            command=self.on_target).pack(side="left", padx=10)

        bar = ttk.Frame(t)
        bar.pack(fill="x")
        ttk.Label(bar, text="Entity:").pack(side="left")
        self.entity_box = ttk.Combobox(bar, state="readonly", width=24)
        self.entity_box.pack(side="left", padx=4)
        self.entity_box.bind("<<ComboboxSelected>>", lambda e: self.show_windows())
        self.cp2_status = ttk.Label(bar, text="Checkpoint 2: not run", style="Status.TLabel")
        self.cp2_status.pack(side="left", padx=16)
        self.cp3_status = ttk.Label(bar, text="Checkpoint 3: not run", style="Status.TLabel")
        self.cp3_status.pack(side="left", padx=16)

        panes = ttk.PanedWindow(t, orient="horizontal")
        panes.pack(fill="both", expand=True, pady=6)
        self.left_frame = ttk.Labelframe(panes, text="Your clean data", padding=4)
        self.left_tree = scrolled_tree(self.left_frame)
        self.left_tree.frame.pack(fill="both", expand=True)
        self.right_frame = ttk.Labelframe(panes, text="ERP format", padding=4)
        self.right_tree = scrolled_tree(self.right_frame)
        self.right_tree.frame.pack(fill="both", expand=True)
        panes.add(self.left_frame, weight=1)
        panes.add(self.right_frame, weight=1)
        self._sync_scroll()

        self.cp2_text = tk.Text(t, height=8, wrap="word", font=("Consolas", 9), state="disabled")
        self.cp2_text.pack(fill="x")

        bottom = ttk.Frame(t)
        bottom.pack(fill="x", pady=(6, 0))
        self.btn_finish = ttk.Button(bottom, text="4. Finish - mark as migrated", command=self.do_finish,
                                     state="disabled")
        self.btn_finish.pack(side="left")
        ttk.Label(bottom, text="   5. Download:").pack(side="left")
        self.dl_buttons = []
        for text, fn in (("All files (archive)", self.dl_all), ("ERP Excel", self.dl_erp_excel),
                         ("Validation report PDF", self.dl_pdf), ("Validation report Excel", self.dl_xlsx),
                         ("CSV files", self.dl_csv)):
            b = ttk.Button(bottom, text=text, command=fn, state="disabled")
            b.pack(side="left", padx=3)
            self.dl_buttons.append(b)

    def _sync_scroll(self):
        """Selecting a row on one side selects the same record on the other."""
        def link(src, dst):
            def on_select(_e):
                sel = src.selection()
                if not sel:
                    return
                idx = src.index(sel[0])
                kids = dst.get_children()
                if idx < len(kids) and dst.selection() != (kids[idx],):
                    dst.selection_set(kids[idx])
                    dst.see(kids[idx])
            src.bind("<<TreeviewSelect>>", on_select)
        link(self.left_tree, self.right_tree)
        link(self.right_tree, self.left_tree)

    def load_clean(self):
        p = filedialog.askopenfilename(title="Load clean dataset", filetypes=[
            ("Clean dataset", "*.xlsx *.csv *.db *.sqlite"), ("All files", "*.*")])
        if p:
            self.stage2_source = Path(p)
            self.loaded_label.configure(text=Path(p).name)
            self.on_target()

    def load_map(self):
        p = filedialog.askopenfilename(title="Value map (entity, target_field, source_value, target_value)",
                                       filetypes=[("CSV or Excel", "*.csv *.xlsx")])
        if not p:
            return
        try:
            self.value_maps = load_value_maps(p)
        except Exception as e:
            messagebox.showerror("Squid", str(e))
            return
        self.map_label.configure(text=Path(p).name)
        self.on_target()

    def on_target(self):
        if self.stage2_source is None or not self.target.get():
            return
        src, tgt, maps = self.stage2_source, self.target.get(), self.value_maps
        self.run_bg("Converting", lambda: convert(src, tgt, value_maps=maps), self.after_convert)

    def after_convert(self, conv):
        self.conversion = conv
        keys = list(conv.tables)
        self.entity_box.configure(values=keys)
        if keys and self.entity_box.get() not in keys:
            self.entity_box.set(keys[0])
        ok = conv.passed
        self.cp2_status.configure(text=f"Checkpoint 2: {'PASSED' if ok else 'FAILED'}",
                                  foreground="#1e7b34" if ok else "#b3261e")
        self.cp3_status.configure(text="Checkpoint 3: not run", foreground="")
        self.btn_finish.configure(state="normal" if ok else "disabled")
        for b in self.dl_buttons:
            b.configure(state="disabled")
        self.show_windows()
        text = conv.summary()
        notes = [f"{t.target_entity.target_name}: {n}" for t in conv.tables.values() for n in t.notes]
        if notes:
            text += "\n\nNotes:\n  " + "\n  ".join(notes)
        if not ok:
            text = ("Checkpoint 2 failed. Fix the clean dataset (or load a value map) and pick the ERP again.\n\n"
                    + text)
        self.set_text(self.cp2_text, text)
        self.status.set(f"Converted for {conv.target.label}.")

    def show_windows(self):
        if not self.conversion:
            return
        key = self.entity_box.get()
        t = self.conversion.tables.get(key)
        if t is None:
            return
        left = t.source[[c for c in t.source.columns if not str(c).startswith("_squid")]]
        fill_tree(self.left_tree, left)
        fill_tree(self.right_tree, t.output)
        self.left_frame.configure(text=f"Your clean data - {t.schema.label} ({len(t.source)} records)")
        self.right_frame.configure(
            text=f"{self.conversion.target.label} - {t.target_entity.target_name} ({len(t.output)} records)")

    def do_finish(self):
        conv = self.conversion
        self.run_bg("Final check", lambda: finalize(conv), self.after_finish)

    def after_finish(self, conv):
        ok = conv.migrated
        self.cp3_status.configure(text=f"Checkpoint 3: {'PASSED - MIGRATED' if ok else 'FAILED'}",
                                  foreground="#1e7b34" if ok else "#b3261e")
        self.set_text(self.cp2_text, conv.summary())
        for b in self.dl_buttons:
            b.configure(state="normal" if ok else "disabled")
        self.status.set("Master data marked as migrated. Download your files." if ok
                        else "Checkpoint 3 failed: totals or counts do not reconcile.")

    # downloads
    def _clean_for_report(self):
        return self.clean_result if self.stage2_source is self.clean_result else None

    def _ask_dir(self):
        d = filedialog.askdirectory(title="Download to folder")
        return Path(d) if d else None

    def dl_all(self):
        d = self._ask_dir()
        if d:
            res = export_all(self.conversion, d, clean=self._clean_for_report())
            messagebox.showinfo("Squid", f"Saved {len(res['files'])} files and archive:\n{res['archive']}")

    def dl_erp_excel(self):
        p = filedialog.asksaveasfilename(defaultextension=".xlsx", initialfile=f"{self.conversion.target.code}_import.xlsx")
        if p:
            write_erp_excel(self.conversion, p)
            self.status.set(f"Saved {p}")

    def dl_pdf(self):
        p = filedialog.asksaveasfilename(defaultextension=".pdf", initialfile="validation_report.pdf")
        if p:
            write_pdf_report(p, self._clean_for_report(), self.conversion)
            self.status.set(f"Saved {p}")

    def dl_xlsx(self):
        p = filedialog.asksaveasfilename(defaultextension=".xlsx", initialfile="validation_report.xlsx")
        if p:
            write_excel_report(p, self._clean_for_report(), self.conversion)
            self.status.set(f"Saved {p}")

    def dl_csv(self):
        d = self._ask_dir()
        if d:
            for e, t in self.conversion.tables.items():
                t.output.to_csv(d / f"{self.conversion.target.code}_{t.target_entity.file_stem or e}.csv",
                                index=False, encoding="utf-8-sig")
            self.status.set(f"Saved CSV files to {d}")


def main():
    SquidApp().mainloop()


if __name__ == "__main__":
    main()
