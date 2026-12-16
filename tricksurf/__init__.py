"""TrickSurf replay tools shared by the desktop app and command line."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def runtime_dir(root: Path) -> Path:
    """Portable apps put the launcher at the root. Source builds use bin/."""
    return root if (root / "svr_launcher64.exe").is_file() else root / "bin"
