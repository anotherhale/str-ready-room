import sys
from pathlib import Path

# `scripts/` is the import root for repository tooling (packages `wingman`, `athena`).
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
