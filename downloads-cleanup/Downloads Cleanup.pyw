# Windows: double-click this file to open Downloads Cleanup (no console window).
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from downloads_cleanup.gui import main  # noqa: E402

main()
