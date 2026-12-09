import sys

if len(sys.argv) == 1:
    # No command given: open the desktop app.
    from .gui import main
else:
    from .cli import main

sys.exit(main())
