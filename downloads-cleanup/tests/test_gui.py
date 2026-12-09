"""Drives the desktop app for real. Skipped when Tkinter or a display isn't available."""

import os
import time
from pathlib import Path

import pytest

tk = pytest.importorskip("tkinter")

from downloads_cleanup.gui import App  # noqa: E402

OLD = time.time() - 200 * 86400


def make(root: Path, rel: str, content: bytes = b"x") -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(content)
    os.utime(p, (OLD, OLD))
    return p


@pytest.fixture
def app(tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    d = tmp_path / "Downloads"
    make(d, "photo.png", b"img")
    make(d, "report.pdf", b"pdf")
    make(d, "song.mp3", b"mp3")
    make(d, "copy-of-report.pdf", b"pdf")
    a = App(root, folder=d, settings_file=tmp_path / "settings.json")
    a.dl = d
    a.tmp = tmp_path
    wait(a)
    yield a
    root.destroy()


def wait(a, timeout=10.0):
    end = time.time() + timeout
    a.root.update()
    while a.busy or not a._events.empty():
        assert time.time() < end, "app stayed busy"
        a.root.update()
        time.sleep(0.01)
    a.root.update()


def test_overview_loads(app):
    assert "4 files" in app.summary.get()
    assert [c for c, _, _ in app.type_rows] == ["Documents", "Images", "Audio"]
    assert len(app.big_tree.get_children()) == 4
    assert any("duplicate" in t for t in app.suggestion_texts)
    assert any("loose file" in t for t in app.suggestion_texts)
    assert str(app.undo_btn.cget("state")) == "disabled"


def test_navigation(app):
    for page in ("organize", "duplicates", "archive", "overview"):
        app.show_page(page)
        app.root.update()
        assert app.page_title.get()
        assert str(app.nav[page].cget("style")) == "NavOn.TButton"


def test_organize_preview_exclude_apply_undo(app):
    app.preview_organize()
    wait(app)
    assert len(app.tree.get_children()) == 4
    assert str(app.apply_btn.cget("state")) == "normal"

    # Keep song.mp3 where it is.
    song = next(i for i in app.tree.get_children() if app.tree.item(i)["values"][0] == "song.mp3")
    app.tree.selection_set(song)
    app.exclude_selected()
    assert len(app.tree.get_children()) == 3

    app.apply_plan(confirm=False)
    wait(app)
    assert (app.dl / "Images/photo.png").exists()
    assert (app.dl / "Documents/report.pdf").exists()
    assert (app.dl / "song.mp3").exists()
    assert app.plan is None
    assert "Done" in app.status.get()
    assert str(app.undo_btn.cget("state")) == "normal"

    app.undo_last(confirm=False)
    wait(app)
    assert (app.dl / "photo.png").exists() and not (app.dl / "Images").exists()
    assert "Restored 3" in app.status.get()


def test_duplicates(app):
    app.preview_dedupe()
    wait(app)
    assert app.plan and [m.src.name for m in app.plan.moves] == ["copy-of-report.pdf"]
    app.apply_plan(confirm=False)
    wait(app)
    assert (app.dl / "_Duplicates/copy-of-report.pdf").exists()


def test_archive_and_remembers_destination(app):
    dest = app.tmp / "Drive"
    app.archive_to.set(str(dest))
    app.older_than.set("90")
    app.archive_type.set("Documents")
    app.preview_archive()
    wait(app)
    assert sorted(m.src.name for m in app.plan.moves) == ["copy-of-report.pdf", "report.pdf"]
    app.apply_plan(confirm=False)
    wait(app)
    assert (dest / "report.pdf").exists() and not (app.dl / "report.pdf").exists()
    assert str(dest) in (app.tmp / "settings.json").read_text()
