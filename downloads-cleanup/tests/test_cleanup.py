import os
import time
import zipfile
from pathlib import Path

import pytest

from downloads_cleanup.categories import DEFAULT_CATEGORIES, load_categories
from downloads_cleanup.cli import main
from downloads_cleanup.core import (
    DUPLICATES_DIR, build_report, execute, list_journals, parse_size, plan_archive,
    plan_dedupe, plan_organize, undo,
)

OLD = time.time() - 200 * 86400


def make(root: Path, rel: str, content: bytes = b"x", mtime: float | None = OLD) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(content)
    if mtime is not None:
        os.utime(p, (mtime, mtime))
    return p


def snapshot(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*")
            if p.is_file() and ".cleanup-journal" not in p.parts}


@pytest.fixture
def downloads(tmp_path):
    d = tmp_path / "Downloads"
    make(d, "photo.JPG", b"img")
    make(d, "report.pdf", b"pdf")
    make(d, "song.mp3", b"mp3")
    make(d, "setup.dmg", b"dmg")
    make(d, "mystery.xyz", b"?")
    make(d, "movie.mp4.crdownload", b"partial")
    make(d, "fresh.pdf", b"new", mtime=None)  # just downloaded
    make(d, ".DS_Store", b"")
    make(d, "MyProject/notes.txt", b"keep me in my folder")
    return d


def test_organize_files_by_type_and_skips_unsafe(downloads):
    plan = plan_organize(downloads, DEFAULT_CATEGORIES)
    execute(plan, log=lambda *_: None)
    files = snapshot(downloads)
    assert "Images/photo.JPG" in files
    assert "Documents/report.pdf" in files
    assert "Audio/song.mp3" in files
    assert "Installers/setup.dmg" in files
    assert "Other/mystery.xyz" in files
    # Left alone: in-progress download, just-modified file, hidden files, user folders.
    assert "movie.mp4.crdownload" in files
    assert "fresh.pdf" in files
    assert ".DS_Store" in files
    assert "MyProject/notes.txt" in files


def test_organize_name_collision(downloads):
    make(downloads, "Documents/report.pdf", b"older")
    execute(plan_organize(downloads, DEFAULT_CATEGORIES), log=lambda *_: None)
    assert (downloads / "Documents/report.pdf").read_bytes() == b"older"
    assert (downloads / "Documents/report (1).pdf").read_bytes() == b"pdf"


def test_organize_by_date(downloads):
    execute(plan_organize(downloads, DEFAULT_CATEGORIES, by_date=True), log=lambda *_: None)
    month = time.strftime("%Y-%m", time.localtime(OLD))
    assert (downloads / "Images" / month / "photo.JPG").exists()


def test_undo_restores_everything(downloads):
    before = snapshot(downloads)
    execute(plan_organize(downloads, DEFAULT_CATEGORIES), log=lambda *_: None)
    assert snapshot(downloads) != before
    undo(downloads, log=lambda *_: None)
    assert snapshot(downloads) == before
    assert not (downloads / "Images").exists()  # empty folders cleaned up


def test_archive_old_files_to_other_drive(tmp_path, downloads):
    drive = tmp_path / "ExternalDrive"
    make(downloads, "big.mov", b"v" * 2000, mtime=OLD)
    plan = plan_archive(downloads, drive, older_than_days=90)
    names = {m.src.name for m in plan.moves}
    assert "fresh.pdf" not in names and "movie.mp4.crdownload" not in names
    assert "notes.txt" in names
    execute(plan, log=lambda *_: None)
    assert (drive / "MyProject/notes.txt").exists()
    assert not (downloads / "big.mov").exists()
    undo(downloads, log=lambda *_: None)
    assert (downloads / "big.mov").exists()


def test_archive_by_size_and_category(tmp_path, downloads):
    make(downloads, "big.mov", b"v" * 2000, mtime=None)
    make(downloads, "big.pdf", b"p" * 2000, mtime=None)
    plan = plan_archive(downloads, tmp_path / "out", larger_than=1000,
                        categories_only=["Videos"], cat_map=DEFAULT_CATEGORIES)
    assert [m.src.name for m in plan.moves] == ["big.mov"]


def test_archive_needs_a_filter(tmp_path, downloads):
    with pytest.raises(ValueError):
        plan_archive(downloads, tmp_path / "out")


def test_archive_zip_and_undo(tmp_path, downloads):
    before = snapshot(downloads)
    plan = plan_archive(downloads, tmp_path / "out", older_than_days=90, compress=True)
    execute(plan, log=lambda *_: None)
    assert plan.zip_path.exists()
    with zipfile.ZipFile(plan.zip_path) as zf:
        assert "report.pdf" in zf.namelist()
        assert zf.read("MyProject/notes.txt") == b"keep me in my folder"
    assert not (downloads / "report.pdf").exists()
    undo(downloads, log=lambda *_: None)
    assert snapshot(downloads) == before
    assert not plan.zip_path.exists()


def test_archive_into_subfolder_does_not_loop(downloads):
    dest = downloads / "Archive"
    execute(plan_archive(downloads, dest, older_than_days=90), log=lambda *_: None)
    plan2 = plan_archive(downloads, dest, older_than_days=90)
    assert plan2.moves == []


def test_dedupe_keeps_oldest(downloads):
    make(downloads, "invoice.pdf", b"same", mtime=OLD)
    make(downloads, "invoice (1).pdf", b"same", mtime=OLD + 100)
    make(downloads, "Documents/invoice-copy.pdf", b"same", mtime=OLD + 200)
    make(downloads, "different.pdf", b"diff", mtime=OLD)
    plan = plan_dedupe(downloads)
    moved = sorted(m.src.name for m in plan.moves)
    assert moved == ["invoice (1).pdf", "invoice-copy.pdf"]
    execute(plan, log=lambda *_: None)
    assert (downloads / "invoice.pdf").exists()
    assert len(list((downloads / DUPLICATES_DIR).iterdir())) == 2
    # Duplicates folder is excluded from later scans.
    assert plan_dedupe(downloads).moves == []


def test_report(downloads):
    make(downloads, "a.zip", b"dup" * 100)
    make(downloads, "b.zip", b"dup" * 100)
    r = build_report(downloads, DEFAULT_CATEGORIES)
    assert r.duplicate_groups == 1 and r.duplicate_bytes == 300
    assert r.largest[0][1] == 300
    assert [p.name for p in r.partials] == ["movie.mp4.crdownload"]
    assert r.old_files >= 5


def test_custom_categories(tmp_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text('{"categories": {"Receipts": [".pdf"], "Raw": ["cr3"]}}')
    cats = load_categories(cfg)
    assert ".pdf" in cats["Receipts"] and ".pdf" not in cats["Documents"]
    assert cats["Raw"] == [".cr3"]


def test_parse_size():
    assert parse_size("500MB") == 500 * 1024**2
    assert parse_size("1.5 gb") == int(1.5 * 1024**3)
    assert parse_size("2048") == 2048


def test_cli_preview_changes_nothing(downloads, capsys):
    before = snapshot(downloads)
    assert main(["organize", "--folder", str(downloads)]) == 0
    assert snapshot(downloads) == before
    assert "Preview only" in capsys.readouterr().out


def test_cli_apply_and_undo(downloads, capsys):
    before = snapshot(downloads)
    assert main(["organize", "--folder", str(downloads), "--apply", "--yes"]) == 0
    assert (downloads / "Images/photo.JPG").exists()
    assert len(list_journals(downloads)) == 1
    assert main(["undo", "--folder", str(downloads)]) == 0
    assert snapshot(downloads) == before
    assert main(["report", "--folder", str(downloads)]) == 0
