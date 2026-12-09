# Downloads Cleanup

Tidy your Downloads folder: file things into folders by type, find duplicates, and move
old or large files to another drive to free up space.

**Safe by default:** every command shows a preview first and changes nothing until you add
`--apply`. Every run is logged, so `undo` puts files back where they were.

Works on Mac, Windows and Linux with Python 3.9 or newer. Nothing else to install.

## Install from Claude (easiest)

The app is also published as a Claude artifact: **https://claude.ai/artifact/2r4msE4mCcjnQyyYRtST5M**

Open that link in the **Claude desktop app** and press **Install as app**. It gets its own
window and icon, asks once for permission to access your files, and needs no Python. Its
source is [`artifact/index.html`](artifact/index.html). It uses the same undo history
(`.cleanup-journal`) as the Python version, so either one can undo the other's moves. The
one thing it doesn't do is zip files when archiving; use the Python version for that.

## Desktop app (Python)

![Downloads Cleanup: overview](docs/screenshot-overview.png)

![Downloads Cleanup: organize preview](docs/screenshot-organize.png)

**Open it by double-clicking:**
- **Mac:** `Downloads Cleanup.command`. The first time, right-click it and choose
  **Open**, because macOS asks before running downloaded scripts.
- **Windows:** `Downloads Cleanup.pyw`
- **Linux:** `downloads-cleanup.sh`

Or from a terminal: `python3 -m downloads_cleanup` (no command opens the app).

**How it works:**
1. **Overview** shows what's in the folder, space by type, your biggest files, and
   suggestions you can click to jump straight to the fix.
2. Pick **Organize**, **Duplicates** or **Free up space** in the sidebar and press **Preview**.
3. Check the list. Select any files you want to keep where they are and press
   **Leave selected out**.
4. Press **Apply changes**. Changed your mind? **Undo last cleanup** in the sidebar puts
   everything back.

It remembers your folder and archive destination between sessions. Use **Change** in the
sidebar to clean a different folder, like your Desktop. It looks the same on Mac,
Windows and Linux.

**Needs Python 3.9+ with Tk:**
- **Windows:** the python.org installer includes Tk.
- **Mac:** the python.org installer includes Tk. If you use Homebrew instead, run
  `brew install python-tk`.
- **Linux:** `sudo apt install python3-tk`

## Install the commands (optional)

```bash
cd downloads-cleanup
pip install .   # adds `downloads-cleanup` (terminal) and `downloads-cleanup-app` (window)
```

The app and the terminal commands do the same things and share the same undo history.

## Terminal commands

Run these as `python3 -m downloads_cleanup <command>`, or as
`downloads-cleanup <command>` once installed.

### `report`: see what's taking up space
```bash
downloads-cleanup report
```
Shows size by file type, your biggest files, how much is old, how much is duplicated,
and any unfinished downloads.

### `organize`: file loose files into folders by type
```bash
downloads-cleanup organize              # preview
downloads-cleanup organize --apply      # do it
downloads-cleanup organize --by-date --apply   # Images/2026-03/, Documents/2026-04/ ...
```
Folders created: Images, Design, Videos, Audio, Documents, Spreadsheets, Presentations,
Archives, Installers, Code, Fonts, Other.

It leaves these alone: folders you already made, hidden/system files, downloads still in
progress (`.crdownload`, `.part`, ...), and anything modified in the last 5 minutes
(change with `--grace`). If a name is taken, it saves as `name (1).ext` and never overwrites.

### `archive`: move files somewhere else to save space
```bash
# Move anything untouched for 6 months to an external drive
downloads-cleanup archive --older-than 180 --to "/Volumes/MyDrive/Downloads Archive" --apply

# Move big videos only
downloads-cleanup archive --larger-than 500MB --category Videos --to "D:\Archive" --apply

# Compress into a single .zip at the destination
downloads-cleanup archive --older-than 90 --zip --to ~/Archive --apply
```
The destination can be an external drive, a NAS, or a cloud-synced folder
(Google Drive, Dropbox, iCloud, OneDrive). Subfolders are kept. With `--zip`, the archive
is checked before any original is removed.

### `dedupe`: find identical files
```bash
downloads-cleanup dedupe --apply
```
Compares actual file contents (not just names). Keeps the oldest copy and moves the
extras into `_Duplicates/` so you can look before you empty it.

### `undo`
```bash
downloads-cleanup undo            # undo the last run
downloads-cleanup undo --list     # see past runs
downloads-cleanup undo --run 20261209-1430   # undo a specific one
```

## Options for every command
- `--folder PATH`: clean a folder other than `~/Downloads` (e.g. your Desktop)
- `--yes`: skip the "Go ahead?" question (useful for scheduling)
- `--show-all`: list every file in the preview
- `--config FILE`: your own categories, for example:

```json
{ "categories": { "Receipts": [".pdf"], "Camera RAW": [".cr3", ".nef"] } }
```

## Run it automatically
- **Mac/Linux** (cron, every Sunday at 9am):
  `0 9 * * 0 downloads-cleanup organize --apply --yes`
- **Windows**: Task Scheduler, action `downloads-cleanup organize --apply --yes`

## Tests
```bash
pip install pytest && python -m pytest
```
The desktop app tests run when a display is available and are skipped otherwise.
