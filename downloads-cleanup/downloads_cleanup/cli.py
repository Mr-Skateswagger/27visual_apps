"""Command-line interface.

Every command that moves files shows a preview first and only acts with --apply.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .categories import load_categories
from .core import (
    DUPLICATES_DIR, Plan, build_report, execute, human_size, list_journals, parse_size,
    plan_archive, plan_dedupe, plan_organize, undo,
)


def default_downloads() -> Path:
    return Path.home() / "Downloads"


def _print_plan(plan: Plan, limit: int) -> None:
    root = plan.root
    if plan.skipped:
        print(f"\nSkipping {len(plan.skipped)} file(s):")
        for p, why in plan.skipped[:limit]:
            print(f"  {p.name}  ({why})")
    if not plan.moves:
        print("\nNothing to do. Your folder is already tidy for this action.")
        return
    verb = "zip into" if plan.zip_path else "move"
    print(f"\nWill {verb} {len(plan.moves)} file(s), {human_size(plan.total_bytes)}:")
    for m in plan.moves[:limit]:
        dst = plan.zip_path if plan.zip_path else m.dst
        try:
            shown = dst.relative_to(root)
        except ValueError:
            shown = dst
        print(f"  {m.src.relative_to(root)}  ->  {shown}   [{m.reason}]")
    if len(plan.moves) > limit:
        print(f"  ... and {len(plan.moves) - limit} more (use --show-all to list them)")


def _run(plan: Plan, args) -> int:
    _print_plan(plan, 10**9 if args.show_all else 25)
    if not plan.moves:
        return 0
    if not args.apply:
        print("\nPreview only. Nothing was changed. Run again with --apply to do it.")
        return 0
    if not args.yes:
        answer = input("\nGo ahead? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            print("Cancelled. Nothing was changed.")
            return 1
    print()
    execute(plan)
    print(f"\nDone. {len(plan.moves)} file(s) handled. "
          f"Changed your mind? Run:  downloads-cleanup undo"
          + (f" --folder \"{plan.root}\"" if plan.root != default_downloads() else ""))
    return 0


def cmd_organize(args) -> int:
    cats = load_categories(args.config)
    plan = plan_organize(args.folder, cats, by_date=args.by_date, grace_minutes=args.grace)
    print(f"Organizing {args.folder}")
    return _run(plan, args)


def cmd_archive(args) -> int:
    cats = load_categories(args.config)
    try:
        plan = plan_archive(
            args.folder, args.to,
            older_than_days=args.older_than,
            larger_than=parse_size(args.larger_than) if args.larger_than else None,
            categories_only=args.category, cat_map=cats, compress=args.zip,
        )
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    where = plan.zip_path or args.to
    print(f"Archiving from {args.folder} to {where}")
    return _run(plan, args)


def cmd_dedupe(args) -> int:
    print(f"Looking for duplicate files in {args.folder} (this reads every file)...")
    plan = plan_dedupe(args.folder)
    if plan.moves:
        print(f"Extra copies go to {DUPLICATES_DIR}/ so you can check them, then empty it "
              f"to free {human_size(plan.total_bytes)}.")
    return _run(plan, args)


def cmd_report(args) -> int:
    cats = load_categories(args.config)
    r = build_report(args.folder, cats, old_days=args.old_days, top=args.top,
                     check_duplicates=not args.no_duplicates)
    print(f"Downloads report: {args.folder}\n")
    print(f"  Files:        {r.total_files}")
    print(f"  Total size:   {human_size(r.total_bytes)}")
    print(f"  Disk free:    {human_size(r.free_bytes)}")
    print("\nBy type:")
    for cat, (n, b) in r.by_category.items():
        print(f"  {cat:<18} {n:>6} files  {human_size(b):>10}")
    print(f"\nLargest {len(r.largest)} files:")
    for p, size in r.largest:
        print(f"  {human_size(size):>10}  {p.relative_to(args.folder)}")
    print("\nWays to save space:")
    print(f"  - {r.old_files} files older than {args.old_days} days "
          f"({human_size(r.old_bytes)}). Try:  archive --older-than {args.old_days} --to <drive>")
    if not args.no_duplicates:
        print(f"  - {r.duplicate_groups} sets of duplicates "
              f"({human_size(r.duplicate_bytes)} of extra copies). Try:  dedupe")
    if r.partials:
        print(f"  - {len(r.partials)} unfinished downloads you may want to delete by hand:")
        for p in r.partials[:10]:
            print(f"      {p.relative_to(args.folder)}")
    return 0


def cmd_undo(args) -> int:
    journals = list_journals(args.folder)
    if args.list:
        if not journals:
            print("No runs to undo.")
        for j in journals:
            print(f"  {j.name}")
        return 0
    if not journals:
        print("Nothing to undo.")
        return 0
    target = journals[-1]
    if args.run:
        matches = [j for j in journals if args.run in j.name]
        if not matches:
            print(f"No run matching '{args.run}'. Use: undo --list", file=sys.stderr)
            return 2
        target = matches[-1]
    print(f"Undoing {target.name}")
    n = undo(args.folder, target)
    print(f"\nRestored {n} file(s).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="downloads-cleanup",
        description="Tidy your Downloads folder: file things by type, find duplicates, "
                    "and move old or large files elsewhere to free up space. "
                    "Everything previews first and can be undone.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p, moves=True):
        p.add_argument("--folder", type=Path, default=default_downloads(),
                       help="Folder to clean (default: your Downloads folder)")
        p.add_argument("--config", type=Path, help="JSON file with custom categories")
        if moves:
            p.add_argument("--apply", action="store_true",
                           help="Actually do it (otherwise just preview)")
            p.add_argument("-y", "--yes", action="store_true",
                           help="Don't ask for confirmation with --apply")
            p.add_argument("--show-all", action="store_true", help="List every file in preview")

    p = sub.add_parser("organize", help="File loose files into folders by type")
    common(p)
    p.add_argument("--by-date", action="store_true",
                   help="Also split each type into YYYY-MM subfolders")
    p.add_argument("--grace", type=int, default=5, metavar="MIN",
                   help="Leave files modified in the last MIN minutes alone (default 5)")
    p.set_defaults(func=cmd_organize)

    p = sub.add_parser("archive", help="Move old or large files to another drive/folder")
    common(p)
    p.add_argument("--to", type=Path, required=True,
                   help="Where to move them, e.g. an external drive or cloud-synced folder")
    p.add_argument("--older-than", type=float, metavar="DAYS",
                   help="Only files not modified in this many days")
    p.add_argument("--larger-than", metavar="SIZE", help="Only files at least this big, e.g. 500MB")
    p.add_argument("--category", action="append",
                   help="Only this type (repeatable), e.g. --category Videos")
    p.add_argument("--zip", action="store_true",
                   help="Compress everything into one .zip at the destination")
    p.set_defaults(func=cmd_archive)

    p = sub.add_parser("dedupe", help=f"Move duplicate copies into {DUPLICATES_DIR}/")
    common(p)
    p.set_defaults(func=cmd_dedupe)

    p = sub.add_parser("report", help="Show what's taking up space")
    common(p, moves=False)
    p.add_argument("--old-days", type=int, default=90, help="What counts as old (default 90)")
    p.add_argument("--top", type=int, default=10, help="How many large files to list")
    p.add_argument("--no-duplicates", action="store_true",
                   help="Skip the duplicate check (faster on huge folders)")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("undo", help="Put files back where they were")
    common(p, moves=False)
    p.add_argument("--list", action="store_true", help="List past runs")
    p.add_argument("--run", help="Undo a specific run (part of its name from --list)")
    p.set_defaults(func=cmd_undo)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.folder = args.folder.expanduser().resolve()
    if not args.folder.is_dir():
        print(f"Folder not found: {args.folder}", file=sys.stderr)
        return 2
    if getattr(args, "to", None):
        args.to = args.to.expanduser()
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
