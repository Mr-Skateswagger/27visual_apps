"""Planning and executing file moves, with a journal so every run can be undone."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .categories import OTHER, category_for, is_ignored, is_partial

JOURNAL_DIR = ".cleanup-journal"
DUPLICATES_DIR = "_Duplicates"
DAY = 86400


@dataclass
class Move:
    src: Path
    dst: Path
    reason: str
    size: int = 0


@dataclass
class Plan:
    action: str
    root: Path
    moves: list[Move] = field(default_factory=list)
    skipped: list[tuple[Path, str]] = field(default_factory=list)
    zip_path: Path | None = None

    @property
    def total_bytes(self) -> int:
        return sum(m.size for m in self.moves)


# --------------------------------------------------------------------------- helpers

def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def parse_size(text: str) -> int:
    """'500MB' -> bytes. Accepts B, KB, MB, GB, TB (case-insensitive)."""
    t = text.strip().upper().replace(" ", "")
    units = {"TB": 1024**4, "GB": 1024**3, "MB": 1024**2, "KB": 1024, "B": 1}
    for unit, mult in units.items():
        if t.endswith(unit):
            return int(float(t[: -len(unit)]) * mult)
    return int(float(t))


def unique_destination(dst: Path, taken: set[Path]) -> Path:
    """Return dst, or 'name (1).ext', 'name (2).ext'... if it already exists."""
    candidate, n = dst, 1
    while candidate.exists() or candidate in taken:
        candidate = dst.with_name(f"{dst.stem} ({n}){dst.suffix}")
        n += 1
    taken.add(candidate)
    return candidate


def iter_files(root: Path, recursive: bool):
    """Yield candidate files, skipping hidden files, system clutter and our own folders."""
    if not recursive:
        for p in sorted(root.iterdir()):
            if p.is_file() and not p.is_symlink() and not is_ignored(p):
                yield p
        return
    skip = {JOURNAL_DIR, DUPLICATES_DIR}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in skip and not d.startswith("."))
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if not p.is_symlink() and not is_ignored(p):
                yield p


def _in_use(p: Path, now: float, grace_minutes: int) -> bool:
    """Treat files modified in the last few minutes as possibly still downloading."""
    return (now - p.stat().st_mtime) < grace_minutes * 60


# --------------------------------------------------------------------------- planners

def plan_organize(root: Path, categories: dict[str, list[str]], by_date: bool = False,
                  grace_minutes: int = 5) -> Plan:
    """File loose files at the top of root into category folders."""
    plan = Plan("organize", root)
    now, taken = time.time(), set()
    for p in iter_files(root, recursive=False):
        if is_partial(p):
            plan.skipped.append((p, "still downloading"))
            continue
        if _in_use(p, now, grace_minutes):
            plan.skipped.append((p, f"modified in the last {grace_minutes} min"))
            continue
        cat = category_for(p, categories)
        folder = root / cat
        if by_date:
            folder = folder / datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m")
        dst = unique_destination(folder / p.name, taken)
        plan.moves.append(Move(p, dst, cat, p.stat().st_size))
    return plan


def plan_archive(root: Path, dest: Path, older_than_days: float | None = None,
                 larger_than: int | None = None, categories_only: list[str] | None = None,
                 cat_map: dict[str, list[str]] | None = None, compress: bool = False) -> Plan:
    """Move old and/or large files to another location (e.g. an external drive)."""
    if older_than_days is None and larger_than is None:
        raise ValueError("Give --older-than and/or --larger-than so we know what to archive.")
    root, dest = root.resolve(), dest.resolve()
    plan = Plan("archive", root)
    now, taken = time.time(), set()
    for p in iter_files(root, recursive=True):
        if dest in p.resolve().parents:
            continue
        if is_partial(p):
            plan.skipped.append((p, "still downloading"))
            continue
        st = p.stat()
        reasons = []
        if older_than_days is not None:
            age = (now - st.st_mtime) / DAY
            if age < older_than_days:
                continue
            reasons.append(f"{age:.0f} days old")
        if larger_than is not None:
            if st.st_size < larger_than:
                continue
            reasons.append(human_size(st.st_size))
        if categories_only and cat_map is not None:
            if category_for(p, cat_map) not in categories_only:
                continue
        rel = p.relative_to(root)
        plan.moves.append(Move(p, unique_destination(dest / rel, taken), ", ".join(reasons),
                               st.st_size))
    if compress:
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        plan.zip_path = unique_destination(dest / f"Downloads-archive-{stamp}.zip", set())
    return plan


def file_hash(p: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def find_duplicates(root: Path) -> list[list[Path]]:
    """Groups of identical files (same content), oldest first in each group."""
    by_size: dict[int, list[Path]] = {}
    for p in iter_files(root, recursive=True):
        if is_partial(p):
            continue
        size = p.stat().st_size
        if size > 0:
            by_size.setdefault(size, []).append(p)
    groups = []
    for same_size in by_size.values():
        if len(same_size) < 2:
            continue
        by_hash: dict[str, list[Path]] = {}
        for p in same_size:
            by_hash.setdefault(file_hash(p), []).append(p)
        for g in by_hash.values():
            if len(g) > 1:
                # Keep the oldest; prefer names without " (1)" / "copy" when ages tie.
                g.sort(key=lambda x: (x.stat().st_mtime, _looks_like_copy(x.name), len(x.name)))
                groups.append(g)
    return groups


def _looks_like_copy(name: str) -> bool:
    low = name.lower()
    return " copy" in low or "(1)" in low or "(2)" in low or "(3)" in low


def plan_dedupe(root: Path) -> Plan:
    """Move every extra copy into _Duplicates (reversible; review then empty it)."""
    plan, taken = Plan("dedupe", root), set()
    for group in find_duplicates(root):
        keep = group[0]
        for extra in group[1:]:
            dst = unique_destination(root / DUPLICATES_DIR / extra.name, taken)
            plan.moves.append(Move(extra, dst, f"same as {keep.relative_to(root)}",
                                   extra.stat().st_size))
    return plan


# --------------------------------------------------------------------------- execution

def _journal_dir(root: Path) -> Path:
    return root / JOURNAL_DIR


def execute(plan: Plan, log=print) -> Path | None:
    """Carry out a plan and write a journal for undo. Returns the journal path."""
    if not plan.moves:
        return None
    done: list[dict] = []
    journal = _journal_dir(plan.root)
    journal.mkdir(exist_ok=True)
    jpath = journal / f"{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}-{plan.action}.json"

    def save():
        jpath.write_text(json.dumps({
            "action": plan.action,
            "root": str(plan.root),
            "created": datetime.now().isoformat(timespec="seconds"),
            "zip_path": str(plan.zip_path) if plan.zip_path else None,
            "moves": done,
        }, indent=2), encoding="utf-8")

    try:
        if plan.zip_path:
            plan.zip_path.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(plan.zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for m in plan.moves:
                    zf.write(m.src, arcname=str(m.src.relative_to(plan.root)))
            # Verify the archive before removing anything.
            with zipfile.ZipFile(plan.zip_path) as zf:
                bad = zf.testzip()
                if bad:
                    raise RuntimeError(f"Archive check failed on {bad}; originals kept.")
            for m in plan.moves:
                m.src.unlink()
                done.append({"src": str(m.src), "dst": str(m.src.relative_to(plan.root)),
                             "zipped": True})
                log(f"  zipped  {m.src.relative_to(plan.root)}")
        else:
            for m in plan.moves:
                m.dst.parent.mkdir(parents=True, exist_ok=True)
                if m.dst.exists():  # appeared since planning
                    m.dst = unique_destination(m.dst, set())
                shutil.move(str(m.src), str(m.dst))
                done.append({"src": str(m.src), "dst": str(m.dst)})
                log(f"  moved   {_short(m.src, plan.root)}  ->  {_short(m.dst, plan.root)}")
    finally:
        if done:
            save()
    return jpath


def _short(p: Path, root: Path) -> str:
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


def list_journals(root: Path) -> list[Path]:
    d = _journal_dir(root)
    return sorted(d.glob("*.json")) if d.exists() else []


def undo(root: Path, journal: Path | None = None, log=print) -> int:
    """Reverse the most recent run (or the given journal). Returns files restored."""
    journals = list_journals(root)
    if journal is None:
        if not journals:
            return 0
        journal = journals[-1]
    data = json.loads(journal.read_text(encoding="utf-8"))
    restored = 0
    zip_path = Path(data["zip_path"]) if data.get("zip_path") else None
    zf = zipfile.ZipFile(zip_path) if zip_path else None
    try:
        for m in reversed(data["moves"]):
            src = Path(m["src"])
            if src.exists():
                log(f"  skip    {src.name} (something is already at the original spot)")
                continue
            src.parent.mkdir(parents=True, exist_ok=True)
            if m.get("zipped"):
                with zf.open(m["dst"].replace(os.sep, "/")) as fin, src.open("wb") as fout:
                    shutil.copyfileobj(fin, fout)
            else:
                dst = Path(m["dst"])
                if not dst.exists():
                    log(f"  missing {dst} (moved or deleted since)")
                    continue
                shutil.move(str(dst), str(src))
                _remove_empty_parents(dst.parent, stop=Path(data["root"]))
            restored += 1
            log(f"  restored {src.name}")
    finally:
        if zf:
            zf.close()
    if zip_path and restored == len(data["moves"]):
        zip_path.unlink()
    journal.rename(journal.with_suffix(".undone"))
    return restored


def _remove_empty_parents(folder: Path, stop: Path) -> None:
    try:
        while folder != stop and folder.exists() and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent
    except OSError:
        pass


# --------------------------------------------------------------------------- report

@dataclass
class Report:
    total_files: int
    total_bytes: int
    by_category: dict[str, tuple[int, int]]
    largest: list[tuple[Path, int]]
    old_files: int
    old_bytes: int
    partials: list[Path]
    duplicate_groups: int
    duplicate_bytes: int
    free_bytes: int


def build_report(root: Path, cat_map: dict[str, list[str]], old_days: int = 90,
                 top: int = 10, check_duplicates: bool = True) -> Report:
    now = time.time()
    files = list(iter_files(root, recursive=True))
    by_cat: dict[str, list[int]] = {}
    sized, partials, old_n, old_b = [], [], 0, 0
    for p in files:
        st = p.stat()
        if is_partial(p):
            partials.append(p)
        cat = category_for(p, cat_map) if not is_partial(p) else "Partial downloads"
        entry = by_cat.setdefault(cat, [0, 0])
        entry[0] += 1
        entry[1] += st.st_size
        sized.append((p, st.st_size))
        if (now - st.st_mtime) / DAY >= old_days:
            old_n += 1
            old_b += st.st_size
    dup_groups, dup_bytes = 0, 0
    if check_duplicates:
        groups = find_duplicates(root)
        dup_groups = len(groups)
        dup_bytes = sum(g[0].stat().st_size * (len(g) - 1) for g in groups)
    sized.sort(key=lambda x: x[1], reverse=True)
    return Report(
        total_files=len(files),
        total_bytes=sum(s for _, s in sized),
        by_category={k: (v[0], v[1]) for k, v in
                     sorted(by_cat.items(), key=lambda kv: kv[1][1], reverse=True)},
        largest=sized[:top],
        old_files=old_n, old_bytes=old_b,
        partials=partials,
        duplicate_groups=dup_groups, duplicate_bytes=dup_bytes,
        free_bytes=shutil.disk_usage(root).free,
    )


__all__ = [
    "Move", "Plan", "Report", "OTHER", "build_report", "execute", "find_duplicates",
    "human_size", "list_journals", "parse_size", "plan_archive", "plan_dedupe",
    "plan_organize", "undo",
]
