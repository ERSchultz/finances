"""Entry point. Run `python simplefin_sync.py` for usage."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from finances.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
