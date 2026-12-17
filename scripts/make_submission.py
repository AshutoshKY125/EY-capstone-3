"""Creates the submission zip from the files that Git tracks, so environments and secrets stay out."""
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).parents[1]
TARGET = ROOT.parent / "Milestone-3_Smart_Hospital.zip"


def main() -> None:
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.splitlines()
    with zipfile.ZipFile(TARGET, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in files:
            archive.write(ROOT / name, f"Milestone-3/{name}")
    forbidden = [f for f in files if f.startswith(".env") or "node_modules/" in f or ".venv/" in f]
    if forbidden:
        sys.exit(f"These files must not be in the submission: {forbidden}")
    print(f"{TARGET} ({TARGET.stat().st_size / 1e6:.1f} MB, {len(files)} files)")


if __name__ == "__main__":
    main()
