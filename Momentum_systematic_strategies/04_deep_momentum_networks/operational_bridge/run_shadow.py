"""Convenience launcher for the local OP-02 shadow CLI from this directory."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from dmn_operational_bridge.shadow import main


if __name__ == "__main__":
    main()
