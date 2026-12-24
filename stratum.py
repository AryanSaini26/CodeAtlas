"""Run the investigator directly from a checkout with Python 3.11+ and Git."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
    from codeatlas.investigation.command import main

    main()
