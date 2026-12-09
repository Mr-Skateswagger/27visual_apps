"""Desktop app (Tkinter, ships with Python): buttons for everything the CLI does.

Flow: pick a page in the sidebar, press Preview, look over the list (leave out
anything you want to keep where it is), then press Apply. Undo is always one click away.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .categories import DEFAULT_CATEGORIES, is_ignored, load_categories
from .core import (
    DUPLICATES_DIR, Plan, build_report, execute, human_size, list_journals,
    plan_archive, plan_dedupe, plan_organize, undo,
)
from .theme import CHART, C, Theme

SETTINGS_FILE = Path.home() / ".downloads_cleanup_gui.json"
ALL_TYPES = "All types"

PAGES = {
    "overview": ("Overview", "overview", "What's in this folder and where your space is going."),
    "organize": ("Organize", "organize", "Sort loose files into folders by type."),
    "duplicates": ("Duplicates", "duplicates", "Find files with exactly the same contents."),
    "archive": ("Free up space", "space", "Move old or large files to another drive or folder."),
}


def open_in_file_manager(path: Path) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class App:
    def __init__(self, root: tk.Tk, folder: Path | None = None, settings_file: Path | None = None):
        self.root = root
        self.settings_file = settings_file or SETTINGS_FILE
        self.settings = self._load_settings()
        self.categories = DEFAULT_CATEGORIES
        if self.settings.get("config"):
            try:
                self.categories = load_categories(Path(self.settings["config"]))
            except (OSError, ValueError):
                pass

        self.folder = tk.StringVar(value=str(folder or self.settings.get("folder")
                                             or Path.home() / "Downloads"))
        self.folder_display = tk.StringVar(value=_pretty_path(self.folder.get()))
        self.folder.trace_add("write", lambda *_: self.folder_display.set(
            _pretty_path(self.folder.get())))
        self.by_date = tk.BooleanVar(value=False)
        self.archive_to = tk.StringVar(value=self.settings.get("archive_to", ""))
        self.older_than = tk.StringVar(value=str(self.settings.get("older_than", 90)))
        self.larger_than = tk.StringVar(value="")
        self.archive_type = tk.StringVar(value=ALL_TYPES)
        self.zip_it = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="Ready")
        self.summary = tk.StringVar(value="")
        self.page_title = tk.StringVar()
        self.page_sub = tk.StringVar()
        self.empty_text = tk.StringVar()
        self.plan: Plan | None = None
        self.page = "overview"
        self.busy = False
        self.type_rows: list[tuple[str, int, int]] = []
        self.suggestion_texts: list[str] = []
        self._events: queue.Queue = queue.Queue()

        self.theme = getattr(root, "_cleanup_theme", None) or Theme(root)
        root._cleanup_theme = self.theme  # type: ignore[attr-defined]
        root.title("Downloads Cleanup")
        root.geometry("1180x820")
        root.minsize(980, 760)
        self._build()
        self.show_page("overview")
        root.after(50, self._poll)
        self.refresh_overview()

    # ----------------------------------------------------------------- settings
    def _load_settings(self) -> dict:
        try:
            return json.loads(self.settings_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_settings(self) -> None:
        self.settings.update({
            "folder": self.folder.get(),
            "archive_to": self.archive_to.get(),
            "older_than": self.older_than.get(),
        })
        try:
            self.settings_file.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
        except OSError:
            pass

    # ----------------------------------------------------------------- layout
    def _build(self) -> None:
        self.root.columnconfigure(2, weight=1)
        self.root.rowconfigure(0, weight=1)
        self._build_sidebar()
        ttk.Frame(self.root, style="Line.TFrame", width=1).grid(row=0, column=1, sticky="ns")

        main = self.main = ttk.Frame(self.root, padding=(32, 26, 32, 24))
        main.grid(row=0, column=2, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(3, weight=1)

        self.progress = ttk.Progressbar(self.root, mode="indeterminate",
                                        style="Thin.Horizontal.TProgressbar")

        ttk.Label(main, textvariable=self.page_title, style="Title.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Label(main, textvariable=self.page_sub, style="Muted.TLabel").grid(
            row=1, column=0, sticky="w", pady=(2, 18))

        self.pages: dict[str, ttk.Frame] = {}
        self._build_overview(main)
        self._build_organize(main)
        self._build_duplicates(main)
        self._build_archive(main)
        self._build_preview(main)

    def _build_sidebar(self) -> None:
        t = self.theme
        side = ttk.Frame(self.root, style="Sidebar.TFrame", padding=(16, 22, 16, 18), width=248)
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        side.columnconfigure(0, weight=1)

        brand = ttk.Frame(side, style="Sidebar.TFrame")
        brand.grid(row=0, column=0, sticky="ew", padx=4, pady=(0, 26))
        ttk.Label(brand, image=t.logo(34), style="Sidebar.TLabel").pack(side="left")
        names = ttk.Frame(brand, style="Sidebar.TFrame")
        names.pack(side="left", padx=10)
        ttk.Label(names, text="Downloads", style="Brand.Sidebar.TLabel").pack(anchor="w")
        ttk.Label(names, text="Cleanup", style="Small.Sidebar.TLabel").pack(anchor="w")

        ttk.Label(side, text="MENU", style="Caption.Sidebar.TLabel").grid(
            row=1, column=0, sticky="w", padx=12, pady=(0, 6))
        self.nav: dict[str, ttk.Button] = {}
        for i, (key, (label, icon, _)) in enumerate(PAGES.items()):
            b = ttk.Button(side, text=f"  {label}", image=t.icon(icon, C["muted"]),
                           compound="left", style="Nav.TButton",
                           command=lambda k=key: self.show_page(k))
            b.grid(row=2 + i, column=0, sticky="ew", pady=1)
            self.nav[key] = b
        side.rowconfigure(10, weight=1)

        card = ttk.Frame(side, style="Inset.TFrame", padding=14)
        card.grid(row=11, column=0, sticky="ew", pady=(0, 10))
        card.columnconfigure(0, weight=1, uniform="folderbtn")
        card.columnconfigure(1, weight=1, uniform="folderbtn")
        ttk.Label(card, text="CLEANING", style="Caption.Inset.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(card, textvariable=self.folder_display, style="Bold.Inset.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(2, 10))
        ttk.Button(card, text="Change", style="SecondarySmall.TButton",
                   command=self.choose_folder).grid(row=2, column=0, sticky="ew", padx=(0, 4))
        ttk.Button(card, text="Open", style="SecondarySmall.TButton",
                   command=self.open_folder).grid(row=2, column=1, sticky="ew")

        self.undo_btn = ttk.Button(side, text="  Undo last cleanup", style="Secondary.TButton",
                                   image=(t.icon("undo", C["text"]), "disabled",
                                          t.icon("undo", C["disabled_fg"])), compound="left",
                                   command=self.undo_last)
        self.undo_btn.grid(row=12, column=0, sticky="ew")
        ttk.Label(side, textvariable=self.status, style="Small.Sidebar.TLabel",
                  wraplength=210).grid(row=13, column=0, sticky="w", padx=4, pady=(10, 0))

    def _card(self, parent, padding=20, **grid) -> ttk.Frame:
        f = ttk.Frame(parent, style="Card.TFrame", padding=padding)
        if grid:
            f.grid(**grid)
        return f

    # ---- overview
    def _build_overview(self, main) -> None:
        page = ttk.Frame(main)
        self.pages["overview"] = page
        page.columnconfigure(0, weight=5, uniform="ov")
        page.columnconfigure(1, weight=6, uniform="ov")
        page.rowconfigure(1, weight=1)

        stats = ttk.Frame(page)
        stats.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 16))
        self.stat_vars = {}
        for i, (key, label) in enumerate((("files", "FILES"), ("size", "TOTAL SIZE"),
                                          ("save", "YOU COULD FREE"), ("free", "FREE ON DISK"))):
            stats.columnconfigure(i, weight=1, uniform="stat")
            c = self._card(stats, padding=(20, 16), row=0, column=i, sticky="ew",
                           padx=(0 if i == 0 else 8, 0))
            ttk.Label(c, text=label, style="Caption.Card.TLabel").pack(anchor="w")
            v = self.stat_vars[key] = tk.StringVar(value="–")
            ttk.Label(c, textvariable=v, style="Stat.Card.TLabel").pack(anchor="w", pady=(6, 0))

        types = self._card(page, row=1, column=0, sticky="nsew", padx=(0, 8))
        ttk.Label(types, text="Space by type", style="H2.Card.TLabel").pack(anchor="w")
        self.chart = tk.Canvas(types, bg=C["surface"], highlightthickness=0, height=200)
        self.chart.pack(fill="both", expand=True, pady=(10, 0))
        self.chart.bind("<Configure>", lambda _e: self._draw_chart())

        big = self._card(page, row=1, column=1, sticky="nsew", padx=(8, 0))
        ttk.Label(big, text="Biggest files", style="H2.Card.TLabel").pack(anchor="w")
        self.big_tree = ttk.Treeview(big, columns=("file", "size"), show="tree", height=6,
                                     selectmode="none")
        self.big_tree.column("#0", width=0, stretch=False)
        self.big_tree.column("file", width=220, stretch=True)
        self.big_tree.column("size", width=90, anchor="e", stretch=False)
        self.big_tree.pack(fill="both", expand=True, pady=(8, 0))

        self.suggest_card = self._card(page, row=2, column=0, columnspan=2, sticky="ew",
                                       pady=(16, 0))
        ttk.Label(self.suggest_card, text="Suggestions", style="H2.Card.TLabel").pack(anchor="w")
        self.suggest_box = ttk.Frame(self.suggest_card, style="Plain.Card.TFrame")
        self.suggest_box.pack(fill="x", pady=(4, 0))

    def _draw_chart(self) -> None:
        cv = self.chart
        cv.delete("all")
        rows = self.type_rows[:6]
        if not rows:
            return
        w = max(cv.winfo_width(), 200)
        f, fb = self.theme.font["body"], self.theme.font["small"]
        top = max(b for _, _, b in rows) or 1
        label_w, size_w, bar_h, gap = 112, 76, 8, 27
        for i, (cat, n, b) in enumerate(rows):
            y = 12 + i * gap
            colour = CHART[i % len(CHART)]
            cv.create_oval(0, y - 4, 8, y + 4, fill=colour, outline="")
            cv.create_text(16, y, text=cat, anchor="w", font=f, fill=C["text"])
            cv.create_text(w, y, text=human_size(b), anchor="e", font=fb, fill=C["muted"])
            x0, x1 = label_w, w - size_w
            cv.create_rectangle(x0, y - bar_h / 2, x1, y + bar_h / 2, fill=C["track"], outline="")
            fill_to = x0 + max(bar_h, (x1 - x0) * b / top)
            cv.create_rectangle(x0, y - bar_h / 2, fill_to, y + bar_h / 2, fill=colour,
                                outline="")
        cv.configure(height=12 + len(rows) * gap)

    # ---- action pages
    def _options_card(self, key: str, heading: str, blurb: str) -> ttk.Frame:
        card = ttk.Frame(self.main, style="Card.TFrame", padding=20)
        self.pages[key] = card
        card.columnconfigure(0, weight=1)
        ttk.Label(card, text=heading, style="H2.Card.TLabel").grid(row=0, column=0, sticky="w")
        text = ttk.Label(card, text=blurb, style="Muted.Card.TLabel", wraplength=520,
                         justify="left")
        text.grid(row=1, column=0, sticky="w", pady=(4, 14))

        def rewrap(e):
            buttons = sum(w.winfo_reqwidth() for w in card.grid_slaves(column=1))
            text.configure(wraplength=max(260, e.width - buttons - 80))
        card.bind("<Configure>", rewrap, add="+")
        return card

    def _build_organize(self, main) -> None:
        card = self._options_card(
            "organize", "Sort loose files into folders",
            "Files go into Images, Documents, Videos, Installers and more. Folders you made "
            "yourself, unfinished downloads and anything from the last 5 minutes are left "
            "alone, and nothing is ever overwritten.")
        row = ttk.Frame(card, style="Plain.Card.TFrame")
        row.grid(row=2, column=0, columnspan=2, sticky="ew")
        ttk.Checkbutton(row, text="Also split by month  (e.g. Images/2026-12)",
                        variable=self.by_date).pack(side="left")
        ttk.Button(card, text="Preview", style="Accent.TButton",
                   command=self.preview_organize).grid(row=0, column=1, rowspan=2, sticky="ne")

    def _build_duplicates(self, main) -> None:
        card = self._options_card(
            "duplicates", "Find duplicate files",
            "Compares the actual contents, so copies are found even when the names differ. "
            f"The oldest copy stays; extras go into “{DUPLICATES_DIR}” so you can check them "
            "before deleting.")
        btns = ttk.Frame(card, style="Plain.Card.TFrame")
        btns.grid(row=0, column=1, rowspan=2, sticky="ne")
        ttk.Button(btns, text=f"Open {DUPLICATES_DIR}", style="Secondary.TButton",
                   command=self.open_duplicates).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="Find duplicates", style="Accent.TButton",
                   command=self.preview_dedupe).pack(side="left")

    def _build_archive(self, main) -> None:
        card = self._options_card(
            "archive", "Move files somewhere else",
            "Send old or large files to an external drive, a NAS, or a Dropbox, Google Drive, "
            "iCloud or OneDrive folder. Subfolders are kept.")
        ttk.Button(card, text="Preview", style="Accent.TButton",
                   command=self.preview_archive).grid(row=0, column=1, rowspan=2, sticky="ne")
        form = ttk.Frame(card, style="Plain.Card.TFrame")
        form.grid(row=2, column=0, columnspan=2, sticky="ew")
        form.columnconfigure(0, weight=1)

        ttk.Label(form, text="Move to", style="Small.Card.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 4))
        dest = ttk.Frame(form, style="Plain.Card.TFrame")
        dest.grid(row=1, column=0, sticky="ew")
        dest.columnconfigure(0, weight=1)
        ttk.Entry(dest, textvariable=self.archive_to).grid(row=0, column=0, sticky="ew")
        ttk.Button(dest, text="  Choose…", style="Secondary.TButton", compound="left",
                   image=self.theme.icon("folder", C["text"]),
                   command=self.choose_archive).grid(row=0, column=1, padx=(8, 0))

        filt = ttk.Frame(form, style="Plain.Card.TFrame")
        filt.grid(row=2, column=0, sticky="w", pady=(14, 0))
        for i, (text, widget) in enumerate((
            ("Not opened in (days)", ttk.Entry(filt, textvariable=self.older_than, width=8)),
            ("Bigger than (MB)", ttk.Entry(filt, textvariable=self.larger_than, width=8)),
            ("Type", ttk.Combobox(filt, textvariable=self.archive_type, state="readonly",
                                  width=16, values=[ALL_TYPES] + list(self.categories)
                                  + ["Other"])),
        )):
            ttk.Label(filt, text=text, style="Small.Card.TLabel").grid(
                row=0, column=i, sticky="w", padx=(0, 16), pady=(0, 4))
            widget.grid(row=1, column=i, sticky="w", padx=(0, 16))
        ttk.Checkbutton(filt, text="Compress into one .zip", variable=self.zip_it).grid(
            row=1, column=3, sticky="w", padx=(4, 0))
        ttk.Label(form, text="Leave a box blank to ignore it.", style="Small.Card.TLabel").grid(
            row=3, column=0, sticky="w", pady=(8, 0))

    def _build_preview(self, main) -> None:
        card = self.preview_card = ttk.Frame(main, style="Card.TFrame", padding=(20, 16, 20, 16))
        card.columnconfigure(0, weight=1)
        card.rowconfigure(1, weight=1)
        head = ttk.Frame(card, style="Plain.Card.TFrame")
        head.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Label(head, text="Preview", style="H2.Card.TLabel").pack(side="left")
        ttk.Label(head, text="Nothing changes until you press Apply",
                  style="Small.Card.TLabel").pack(side="left", padx=10, pady=(3, 0))

        holder = ttk.Frame(card, style="Plain.Card.TFrame")
        holder.grid(row=1, column=0, columnspan=2, sticky="nsew")
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)
        cols = ("file", "to", "why", "size")
        self.tree = ttk.Treeview(holder, columns=cols, show="headings", selectmode="extended")
        for col, text, width, anchor in (
            ("file", "FILE", 230, "w"), ("to", "GOES TO", 250, "w"),
            ("why", "WHY", 140, "w"), ("size", "SIZE", 80, "e"),
        ):
            self.tree.heading(col, text=text, anchor=anchor)
            self.tree.column(col, width=width, anchor=anchor, stretch=col != "size")
        self.tree.tag_configure("skipped", foreground=C["subtle"])
        sb = ttk.Scrollbar(holder, orient="vertical", command=self.tree.yview)

        def autohide(first, last):
            sb.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                sb.grid_remove()
            else:
                sb.grid()
        self.tree.configure(yscrollcommand=autohide)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.empty = ttk.Label(holder, textvariable=self.empty_text, style="Muted.Card.TLabel",
                               justify="center", anchor="center")

        ttk.Frame(card, style="Line.TFrame", height=1).grid(row=2, column=0, columnspan=2,
                                                           sticky="ew", pady=(10, 12))
        self.plan_label = ttk.Label(card, text="", style="Muted.Card.TLabel")
        self.plan_label.grid(row=3, column=0, sticky="w")
        bar = ttk.Frame(card, style="Plain.Card.TFrame")
        bar.grid(row=3, column=1, sticky="e")
        self.exclude_btn = ttk.Button(bar, text="Leave selected out", style="Secondary.TButton",
                                      command=self.exclude_selected, state="disabled")
        self.exclude_btn.pack(side="left")
        self.clear_btn = ttk.Button(bar, text="Clear", style="Secondary.TButton",
                                    command=self.clear_plan, state="disabled")
        self.clear_btn.pack(side="left", padx=8)
        self.apply_btn = ttk.Button(bar, text="Apply changes", style="Accent.TButton",
                                    command=self.apply_plan, state="disabled")
        self.apply_btn.pack(side="left")

    # ----------------------------------------------------------------- navigation
    def show_page(self, key: str) -> None:
        self.page = key
        title, _, sub = PAGES[key]
        self.page_title.set(title)
        self.page_sub.set(self.summary.get() if key == "overview" and self.summary.get() else sub)
        for k, b in self.nav.items():
            on = k == key
            b.configure(style="NavOn.TButton" if on else "Nav.TButton",
                        image=self.theme.icon(PAGES[k][1], C["accent"] if on else C["muted"]))
        for frame in self.pages.values():
            frame.grid_forget()
        self.preview_card.grid_forget()
        if key == "overview":
            self.pages[key].grid(row=3, column=0, sticky="nsew")
        else:
            self.pages[key].grid(row=2, column=0, sticky="ew", pady=(0, 16))
            self.preview_card.grid(row=3, column=0, sticky="nsew")
        self.clear_plan()

    # ----------------------------------------------------------------- background work
    def _run(self, label: str, work, on_done) -> None:
        """Run `work()` off the UI thread, then call `on_done(result)` on it."""
        if self.busy:
            return
        self.busy = True
        self.status.set(label)
        self.progress.place(in_=self.main, relx=0, rely=0, relwidth=1, y=-26, x=-32, width=64)
        self.progress.start(10)
        for b in (self.apply_btn, self.undo_btn):
            b.configure(state="disabled")

        def worker():
            try:
                self._events.put(("done", on_done, work()))
            except Exception as e:  # noqa: BLE001 - shown to the user
                self._events.put(("error", None, e))

        threading.Thread(target=worker, daemon=True).start()

    def _poll(self) -> None:
        try:
            while True:
                kind, cb, payload = self._events.get_nowait()
                self.busy = False
                self.progress.stop()
                self.progress.place_forget()
                if kind == "error":
                    self.status.set("Something went wrong.")
                    messagebox.showerror("Downloads Cleanup", str(payload), parent=self.root)
                    self._update_plan_buttons()
                else:
                    cb(payload)
        except queue.Empty:
            pass
        self.root.after(50, self._poll)

    def folder_path(self) -> Path | None:
        p = Path(self.folder.get()).expanduser()
        if not p.is_dir():
            messagebox.showerror("Folder not found", f"Can't find:\n{p}", parent=self.root)
            return None
        return p.resolve()

    # ----------------------------------------------------------------- overview
    def refresh_overview(self, message: str | None = None) -> None:
        root = self.folder_path()
        if root is None:
            return

        def work():
            r = build_report(root, self.categories, old_days=90, top=6)
            loose = sum(1 for p in root.iterdir() if p.is_file() and not is_ignored(p))
            return r, loose

        def done(result):
            self._show_report(*result)
            self.status.set(message or "Ready")

        self._run("Looking through your files…", work, done)

    def _show_report(self, r, loose: int) -> None:
        self.summary.set(f"{r.total_files:,} files  ·  {human_size(r.total_bytes)}")
        if self.page == "overview":
            self.page_sub.set(self.summary.get())
        self.stat_vars["files"].set(f"{r.total_files:,}")
        self.stat_vars["size"].set(human_size(r.total_bytes))
        self.stat_vars["save"].set(human_size(r.duplicate_bytes + r.old_bytes))
        self.stat_vars["free"].set(human_size(r.free_bytes))

        self.type_rows = [(cat, n, b) for cat, (n, b) in r.by_category.items()]
        self._draw_chart()

        root = Path(self.folder.get()).expanduser().resolve()
        self.big_tree.delete(*self.big_tree.get_children())
        for p, size in r.largest:
            self.big_tree.insert("", "end", values=(str(p.relative_to(root)), human_size(size)))

        for w in self.suggest_box.winfo_children():
            w.destroy()
        items = []
        if loose:
            items.append((f"{loose:,} loose file(s) sitting at the top of the folder",
                          "Organize", lambda: self.show_page("organize")))
        if r.duplicate_groups:
            items.append((f"{human_size(r.duplicate_bytes)} taken up by duplicate copies",
                          "Review duplicates", lambda: self.show_page("duplicates")))
        if r.old_files:
            items.append((f"{r.old_files:,} file(s) ({human_size(r.old_bytes)}) untouched for "
                          "90+ days", "Free up space", lambda: self.show_page("archive")))
        if r.partials:
            items.append((f"{len(r.partials)} unfinished download(s) you can probably delete",
                          "Open folder", self.open_folder))
        items = items[:3]  # keep the overview compact; the most useful come first
        self.suggestion_texts = [t for t, _, _ in items]
        if not items:
            ttk.Label(self.suggest_box, text="✓  Everything looks tidy.",
                      style="Success.Card.TLabel").pack(anchor="w", pady=6)
        for i, (text, btn, cmd) in enumerate(items):
            if i:
                ttk.Frame(self.suggest_box, style="Line.TFrame", height=1).pack(fill="x")
            row = ttk.Frame(self.suggest_box, style="Plain.Card.TFrame")
            row.pack(fill="x", pady=4)
            ttk.Label(row, text=text, style="Card.TLabel").pack(side="left")
            ttk.Button(row, text=f"{btn}  →", style="SoftSmall.TButton",
                       command=cmd).pack(side="right")
        self._update_plan_buttons()

    # ----------------------------------------------------------------- previews
    def preview_organize(self) -> None:
        root = self.folder_path()
        if root:
            by_date = self.by_date.get()
            self._run("Working out where things go…",
                      lambda: plan_organize(root, self.categories, by_date=by_date),
                      self._show_plan)

    def preview_dedupe(self) -> None:
        root = self.folder_path()
        if root:
            self._run("Comparing files. This can take a minute…",
                      lambda: plan_dedupe(root), self._show_plan)

    def preview_archive(self) -> None:
        root = self.folder_path()
        if not root:
            return
        dest = self.archive_to.get().strip()
        if not dest:
            messagebox.showinfo("Choose where to move files",
                                "Pick a destination first, like an external drive or a "
                                "cloud-synced folder.", parent=self.root)
            return
        try:
            days = float(self.older_than.get()) if self.older_than.get().strip() else None
            mb = float(self.larger_than.get()) if self.larger_than.get().strip() else None
        except ValueError:
            messagebox.showerror("Check the numbers",
                                 "Days and MB need to be numbers (or left blank).",
                                 parent=self.root)
            return
        if days is None and mb is None:
            messagebox.showinfo("Narrow it down",
                                "Fill in days, MB, or both, so we don't move everything.",
                                parent=self.root)
            return
        cat = self.archive_type.get()
        kwargs = dict(
            older_than_days=days,
            larger_than=int(mb * 1024 * 1024) if mb is not None else None,
            categories_only=None if cat == ALL_TYPES else [cat],
            cat_map=self.categories, compress=self.zip_it.get(),
        )
        self._save_settings()
        self._run("Finding files to move…",
                  lambda: plan_archive(root, Path(dest).expanduser(), **kwargs),
                  self._show_plan)

    def _show_plan(self, plan: Plan) -> None:
        self.plan = plan
        self.tree.delete(*self.tree.get_children())
        for i, m in enumerate(plan.moves):
            to = plan.zip_path if plan.zip_path else m.dst
            self.tree.insert("", "end", iid=str(i), values=(
                _rel(m.src, plan.root), _rel(to, plan.root), m.reason, human_size(m.size)))
        for p, why in plan.skipped:
            self.tree.insert("", "end", values=(_rel(p, plan.root), "Left alone", why, ""),
                             tags=("skipped",))
        self.status.set("Ready")
        self._update_plan_buttons()

    def _update_plan_buttons(self) -> None:
        plan = self.plan
        has = bool(plan and plan.moves)
        if plan is None:
            self.plan_label.configure(text="")
            if not self.empty_text.get().startswith("✓"):
                button = "Find duplicates" if self.page == "duplicates" else "Preview"
                self.empty_text.set(f"Press {button} to see what would change.\n"
                                    "You can check every file before anything moves.")
        elif not plan.moves:
            self.plan_label.configure(text="")
            self.empty_text.set("Nothing to do here. Already tidy!")
        else:
            verb = "zip" if plan.zip_path else "move"
            self.plan_label.configure(
                text=f"Ready to {verb} {len(plan.moves):,} file(s)  ·  "
                     f"{human_size(plan.total_bytes)}")
        if self.tree.get_children():
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.5, anchor="center")
        state = "normal" if has and not self.busy else "disabled"
        self.apply_btn.configure(state=state)
        self.exclude_btn.configure(state=state)
        self.clear_btn.configure(state="normal" if plan is not None else "disabled")
        self.undo_btn.configure(
            state="normal" if not self.busy and self._has_undo() else "disabled")

    def _has_undo(self) -> bool:
        p = Path(self.folder.get()).expanduser()
        return p.is_dir() and bool(list_journals(p.resolve()))

    def exclude_selected(self) -> None:
        if not self.plan:
            return
        drop = {int(i) for i in self.tree.selection() if i.isdigit()}
        if not drop:
            messagebox.showinfo("Select files", "Click the files you want to keep where they "
                                "are (Ctrl/⌘-click for several), then press this again.",
                                parent=self.root)
            return
        self.plan.moves = [m for i, m in enumerate(self.plan.moves) if i not in drop]
        self._show_plan(self.plan)

    def clear_plan(self) -> None:
        self.plan = None
        self.empty_text.set("")
        self.tree.delete(*self.tree.get_children())
        self._update_plan_buttons()

    # ----------------------------------------------------------------- apply / undo
    def apply_plan(self, confirm: bool = True) -> None:
        plan = self.plan
        if not plan or not plan.moves:
            return
        what = (f"zip {len(plan.moves):,} file(s) into\n{plan.zip_path}\nand remove the "
                f"originals" if plan.zip_path else f"move {len(plan.moves):,} file(s)")
        if confirm and not messagebox.askyesno(
                "Apply changes?", f"This will {what} ({human_size(plan.total_bytes)}).\n\n"
                                  "You can undo it afterwards.", parent=self.root):
            return
        self._run("Moving files…", lambda: (execute(plan, log=lambda *_: None), len(plan.moves)),
                  self._applied)

    def _applied(self, result) -> None:
        _, n = result
        self.clear_plan()
        self.empty_text.set(f"✓  Done. {n:,} file(s) handled.\n"
                            "Changed your mind? Use Undo in the sidebar.")
        self._update_plan_buttons()
        self.refresh_overview(f"Done: {n:,} file(s) handled. Use Undo if you change your mind.")

    def undo_last(self, confirm: bool = True) -> None:
        root = self.folder_path()
        if not root:
            return
        journals = list_journals(root)
        if not journals:
            messagebox.showinfo("Nothing to undo", "There's no cleanup to undo in this folder.",
                                parent=self.root)
            return
        if confirm and not messagebox.askyesno(
                "Undo?", "Put the files from the last cleanup back where they were?",
                parent=self.root):
            return

        def done(n):
            self.clear_plan()
            self.refresh_overview(f"Restored {n:,} file(s).")

        self._run("Putting files back…", lambda: undo(root, journals[-1], log=lambda *_: None),
                  done)

    # ----------------------------------------------------------------- folder buttons
    def choose_folder(self) -> None:
        d = filedialog.askdirectory(initialdir=self.folder.get(), parent=self.root,
                                    title="Choose the folder to clean")
        if d:
            self.folder.set(d)
            self._save_settings()
            self.clear_plan()
            self.refresh_overview()

    def choose_archive(self) -> None:
        d = filedialog.askdirectory(parent=self.root, title="Where should files be moved?",
                                    initialdir=self.archive_to.get() or str(Path.home()))
        if d:
            self.archive_to.set(d)
            self._save_settings()

    def open_folder(self) -> None:
        root = self.folder_path()
        if root:
            open_in_file_manager(root)

    def open_duplicates(self) -> None:
        root = self.folder_path()
        if not root:
            return
        d = root / DUPLICATES_DIR
        if d.is_dir():
            open_in_file_manager(d)
        else:
            messagebox.showinfo("No duplicates folder yet",
                                "Run Find duplicates and Apply first.", parent=self.root)


def _pretty_path(text: str, limit: int = 30) -> str:
    """'/Users/me/Downloads' -> '~/Downloads', shortened in the middle if very long."""
    home = str(Path.home())
    if text.startswith(home):
        text = "~" + text[len(home):]
    if len(text) > limit:
        text = text[: limit // 2 - 1] + "…" + text[-(limit // 2):]
    return text


def _rel(p: Path, root: Path) -> str:
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if sys.platform.startswith("win"):
        try:  # crisp text on high-DPI Windows screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
    root = tk.Tk()
    App(root, folder=Path(args[0]) if args else None)
    root.mainloop()
    return 0


__all__ = ["App", "main"]

if __name__ == "__main__":
    sys.exit(main())
