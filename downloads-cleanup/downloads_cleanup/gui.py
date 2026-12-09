"""Desktop app (Tkinter, ships with Python): buttons for everything the CLI does.

Flow: pick an action, press Preview, look over the list (remove anything you want
to keep where it is), then press Apply. Undo is always one click away.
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

from .categories import DEFAULT_CATEGORIES, load_categories
from .core import (
    DUPLICATES_DIR, Plan, build_report, execute, human_size, list_journals,
    plan_archive, plan_dedupe, plan_organize, undo,
)

SETTINGS_FILE = Path.home() / ".downloads_cleanup_gui.json"
ALL_TYPES = "All types"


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
        self.by_date = tk.BooleanVar(value=False)
        self.archive_to = tk.StringVar(value=self.settings.get("archive_to", ""))
        self.older_than = tk.StringVar(value=str(self.settings.get("older_than", 90)))
        self.larger_than = tk.StringVar(value="")
        self.archive_type = tk.StringVar(value=ALL_TYPES)
        self.zip_it = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="Ready.")
        self.summary = tk.StringVar(value="")
        self.plan: Plan | None = None
        self.busy = False
        self._events: queue.Queue = queue.Queue()

        root.title("Downloads Cleanup")
        root.geometry("1040x700")
        root.minsize(820, 560)
        self._build()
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
        style = ttk.Style(self.root)
        if "clam" in style.theme_names() and sys.platform.startswith("linux"):
            style.theme_use("clam")
        style.configure("Title.TLabel", font=("TkDefaultFont", 16, "bold"))
        style.configure("Summary.TLabel", font=("TkDefaultFont", 11))
        style.configure("Hint.TLabel", foreground="#555")
        style.configure("Accent.TButton", font=("TkDefaultFont", 11, "bold"))

        outer = ttk.Frame(self.root, padding=12)
        outer.pack(fill="both", expand=True)

        # Header: folder picker
        head = ttk.Frame(outer)
        head.pack(fill="x")
        ttk.Label(head, text="Downloads Cleanup", style="Title.TLabel").pack(side="left")
        ttk.Button(head, text="Open folder", command=self.open_folder).pack(side="right")
        ttk.Button(head, text="Change…", command=self.choose_folder).pack(side="right", padx=4)
        self.folder_display = tk.StringVar()
        self.folder.trace_add("write", lambda *_: self.folder_display.set(
            _pretty_path(self.folder.get())))
        self.folder_display.set(_pretty_path(self.folder.get()))
        ttk.Label(head, textvariable=self.folder_display, style="Hint.TLabel").pack(
            side="right", padx=8)
        ttk.Label(head, text="Cleaning:").pack(side="right")

        sumrow = ttk.Frame(outer)
        sumrow.pack(fill="x", pady=(8, 8))
        ttk.Label(sumrow, textvariable=self.summary, style="Summary.TLabel").pack(side="left")
        ttk.Button(sumrow, text="Refresh", command=self.refresh_overview).pack(side="right")

        # Footer (packed before the expanding preview so it always stays visible)
        foot = ttk.Frame(outer)
        foot.pack(side="bottom", fill="x", pady=(8, 0))
        self.undo_btn = ttk.Button(foot, text="↶ Undo last cleanup", command=self.undo_last)
        self.undo_btn.pack(side="left")
        self.progress = ttk.Progressbar(foot, mode="indeterminate", length=140)
        self.progress.pack(side="right")
        ttk.Label(foot, textvariable=self.status, style="Hint.TLabel").pack(side="right", padx=8)

        # Action tabs
        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill="x")
        self._build_overview_tab()
        self._build_organize_tab()
        self._build_duplicates_tab()
        self._build_archive_tab()

        # Shared preview
        prev = ttk.LabelFrame(outer, text="Preview: nothing changes until you press Apply",
                              padding=8)
        prev.pack(fill="both", expand=True, pady=(10, 0))
        cols = ("file", "to", "why", "size")
        self.tree = ttk.Treeview(prev, columns=cols, show="headings", selectmode="extended")
        for col, text, width, anchor in (
            ("file", "File", 300, "w"), ("to", "Goes to", 320, "w"),
            ("why", "Why", 200, "w"), ("size", "Size", 90, "e"),
        ):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor=anchor, stretch=col != "size")
        sb = ttk.Scrollbar(prev, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        prev.rowconfigure(0, weight=1)
        prev.columnconfigure(0, weight=1)

        bar = ttk.Frame(prev)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.plan_label = ttk.Label(bar, text="Choose an action above and press Preview.")
        self.plan_label.pack(side="left")
        self.apply_btn = ttk.Button(bar, text="Apply", style="Accent.TButton",
                                    command=self.apply_plan, state="disabled")
        self.apply_btn.pack(side="right")
        self.clear_btn = ttk.Button(bar, text="Clear", command=self.clear_plan, state="disabled")
        self.clear_btn.pack(side="right", padx=4)
        self.exclude_btn = ttk.Button(bar, text="Leave selected where they are",
                                      command=self.exclude_selected, state="disabled")
        self.exclude_btn.pack(side="right", padx=4)
        self.tabs.bind("<<NotebookTabChanged>>", lambda _e: self.clear_plan())

    def _tab(self, title: str, blurb: str) -> ttk.Frame:
        f = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(f, text=title)
        ttk.Label(f, text=blurb, style="Hint.TLabel", wraplength=900,
                  justify="left").grid(row=0, column=0, columnspan=8, sticky="w", pady=(0, 8))
        return f

    def _build_overview_tab(self) -> None:
        f = self._tab("Overview", "What's in this folder and where the space is going.")
        self.types_tree = ttk.Treeview(f, columns=("type", "files", "size"), show="headings",
                                       height=6)
        for col, text, w, a in (("type", "Type", 150, "w"), ("files", "Files", 60, "e"),
                                ("size", "Size", 90, "e")):
            self.types_tree.heading(col, text=text)
            self.types_tree.column(col, width=w, anchor=a)
        self.types_tree.grid(row=1, column=0, sticky="nw")
        self.big_tree = ttk.Treeview(f, columns=("file", "size"), show="headings", height=6)
        self.big_tree.heading("file", text="Biggest files")
        self.big_tree.heading("size", text="Size")
        self.big_tree.column("file", width=270)
        self.big_tree.column("size", width=80, anchor="e")
        self.big_tree.grid(row=1, column=1, sticky="nw", padx=(16, 0))
        self.tips = ttk.Label(f, text="", justify="left", wraplength=300)
        self.tips.grid(row=1, column=2, sticky="nw", padx=(16, 0))

    def _build_organize_tab(self) -> None:
        f = self._tab("Organize",
                      "Sorts loose files into folders by type (Images, Documents, Videos, "
                      "Installers…). Folders you made yourself, unfinished downloads and files "
                      "from the last 5 minutes are left alone. Nothing is ever overwritten.")
        ttk.Checkbutton(f, text="Also split by month (e.g. Images/2026-12)",
                        variable=self.by_date).grid(row=1, column=0, sticky="w")
        ttk.Button(f, text="Preview", style="Accent.TButton",
                   command=self.preview_organize).grid(row=1, column=1, padx=16)

    def _build_duplicates_tab(self) -> None:
        f = self._tab("Duplicates",
                      "Finds files with exactly the same contents, even if the names differ. "
                      f"Keeps the oldest copy and moves the extras into “{DUPLICATES_DIR}” so "
                      "you can check them before deleting.")
        ttk.Button(f, text="Find duplicates", style="Accent.TButton",
                   command=self.preview_dedupe).grid(row=1, column=0, sticky="w")
        ttk.Button(f, text=f"Open {DUPLICATES_DIR}",
                   command=self.open_duplicates).grid(row=1, column=1, padx=8)

    def _build_archive_tab(self) -> None:
        f = self._tab("Free up space",
                      "Moves old or large files somewhere else: an external drive, NAS, or a "
                      "Dropbox / Google Drive / iCloud / OneDrive folder. Subfolders are kept.")
        ttk.Label(f, text="Move to:").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.archive_to, width=50).grid(row=1, column=1, columnspan=4,
                                                                  sticky="we", padx=4)
        ttk.Button(f, text="Choose…", command=self.choose_archive).grid(row=1, column=5)

        ttk.Label(f, text="Not opened in:").grid(row=2, column=0, sticky="w", pady=(8, 0))
        days = ttk.Frame(f)
        days.grid(row=2, column=1, sticky="w", padx=4, pady=(8, 0))
        ttk.Spinbox(days, from_=0, to=3650, increment=30, width=6,
                    textvariable=self.older_than).pack(side="left")
        ttk.Label(days, text="days (blank = any age)").pack(side="left", padx=4)

        ttk.Label(f, text="Bigger than:").grid(row=2, column=2, sticky="w", padx=(16, 0),
                                               pady=(8, 0))
        size = ttk.Frame(f)
        size.grid(row=2, column=3, sticky="w", padx=4, pady=(8, 0))
        ttk.Entry(size, textvariable=self.larger_than, width=7).pack(side="left")
        ttk.Label(size, text="MB (blank = any size)").pack(side="left", padx=4)

        ttk.Label(f, text="Type:").grid(row=3, column=0, sticky="w", pady=(8, 0))
        types = [ALL_TYPES] + list(self.categories) + ["Other"]
        ttk.Combobox(f, textvariable=self.archive_type, values=types, state="readonly",
                     width=16).grid(row=3, column=1, sticky="w", padx=4, pady=(8, 0))
        ttk.Checkbutton(f, text="Compress into one .zip", variable=self.zip_it).grid(
            row=3, column=2, columnspan=2, sticky="w", padx=(16, 0), pady=(8, 0))
        ttk.Button(f, text="Preview", style="Accent.TButton",
                   command=self.preview_archive).grid(row=3, column=5, pady=(8, 0))
        f.columnconfigure(4, weight=1)

    # ----------------------------------------------------------------- background work
    def _run(self, label: str, work, on_done) -> None:
        """Run `work()` off the UI thread, then call `on_done(result)` on it."""
        if self.busy:
            return
        self.busy = True
        self.status.set(label)
        self.progress.start(12)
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
                self.undo_btn.configure(state="normal")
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
    def refresh_overview(self) -> None:
        root = self.folder_path()
        if root is None:
            return
        self._run("Looking through your files…",
                  lambda: build_report(root, self.categories, old_days=90, top=8),
                  self._show_report)

    def _show_report(self, r) -> None:
        self.summary.set(
            f"{r.total_files:,} files  ·  {human_size(r.total_bytes)}  ·  "
            f"{human_size(r.free_bytes)} free on this disk")
        self.types_tree.delete(*self.types_tree.get_children())
        for cat, (n, b) in r.by_category.items():
            self.types_tree.insert("", "end", values=(cat, n, human_size(b)))
        self.big_tree.delete(*self.big_tree.get_children())
        root = Path(self.folder.get()).expanduser().resolve()
        for p, size in r.largest:
            self.big_tree.insert("", "end", values=(str(p.relative_to(root)), human_size(size)))
        tips = ["Ways to save space:"]
        if r.duplicate_groups:
            tips.append(f"• {human_size(r.duplicate_bytes)} of duplicates: see Duplicates")
        if r.old_files:
            tips.append(f"• {human_size(r.old_bytes)} untouched for 90+ days "
                        f"({r.old_files} files): see Free up space")
        if r.partials:
            tips.append(f"• {len(r.partials)} unfinished download(s) you can likely delete")
        if len(tips) == 1:
            tips.append("• Looks tidy already!")
        self.tips.configure(text="\n".join(tips))
        self.status.set("Ready.")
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
            self._run("Comparing files (this can take a minute)…",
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
            self.tree.insert("", "end", values=(_rel(p, plan.root), "(left alone)", why, ""),
                             tags=("skipped",))
        self.tree.tag_configure("skipped", foreground="#888")
        self.status.set("Ready.")
        self._update_plan_buttons()

    def _update_plan_buttons(self) -> None:
        plan = self.plan
        has = bool(plan and plan.moves)
        if plan is None:
            self.plan_label.configure(text="Choose an action above and press Preview.")
        elif not plan.moves:
            self.plan_label.configure(text="Nothing to do here. Already tidy!")
        else:
            verb = "zip" if plan.zip_path else "move"
            self.plan_label.configure(
                text=f"Ready to {verb} {len(plan.moves):,} file(s), "
                     f"{human_size(plan.total_bytes)}.")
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
        self.plan = None
        self.tree.delete(*self.tree.get_children())
        self.refresh_overview_after(f"Done: {n:,} file(s) handled. Use Undo if you change "
                                    "your mind.")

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
        self._run("Putting files back…", lambda: undo(root, journals[-1], log=lambda *_: None),
                  lambda n: self.refresh_overview_after(f"Restored {n:,} file(s)."))

    def refresh_overview_after(self, message: str) -> None:
        self.clear_plan()
        root = Path(self.folder.get()).expanduser().resolve()

        def done(r):
            self._show_report(r)
            self.status.set(message)

        self._run("Updating…", lambda: build_report(root, self.categories, old_days=90, top=8),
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


def _pretty_path(text: str, limit: int = 48) -> str:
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
