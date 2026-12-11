"""Build source and collector archives from an explicit public-file allowlist."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
VERSION = "0.1.0"
MOD_FILES = (
    "mod.ini", "main.lua", "config.ui.json", "snapshot.schema.json",
    "README.md", "THIRD_PARTY_LICENSE.txt",
)
PUBLIC_FILES = (
    ".gitignore", ".github/workflows/tests.yml", "LICENSE", "README.md",
    "THIRD_PARTY.md", "CHANGELOG.txt", "requirements-dev.txt", "core.py",
    "ui.py", "package.py", "Start.cmd", "Demo.cmd", "Verify.cmd",
    "tests/test_core.py", "tests/test_ui_smoke.py",
    "collector/tests/test_collector.py",
    *(f"collector/{name}" for name in MOD_FILES),
)


def build(output_dir: Path) -> list[Path]:
    # Validate every input before creating any archive. Never walk runtime dirs.
    missing = [name for name in PUBLIC_FILES if not (ROOT / name).is_file()]
    if missing:
        raise FileNotFoundError("Missing release sources: " + ", ".join(missing))
    output_dir.mkdir(parents=True, exist_ok=True)
    source = output_dir / f"KiboLite-{VERSION}.zip"
    collector = output_dir / f"kibo.lite-{VERSION}.zip"
    for archive, entries in (
        (source, [(name, f"KiboLite/{name}") for name in PUBLIC_FILES]),
        (collector, [(f"collector/{name}", name) for name in MOD_FILES]),
    ):
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for name, arcname in entries:
                bundle.write(ROOT / name, arcname)
    checksum = output_dir / "SHA256SUMS.txt"
    checksum.write_text("".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
        for path in (source, collector)
    ), encoding="ascii")
    return [source, collector, checksum]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    for artifact in build(args.output_dir):
        print(artifact.resolve())
