"""Builds, tests and zips the standalone bridge: python build_bundle.py [--models-dir DIR]"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

PACKAGING = Path(__file__).resolve().parent
DIST = PACKAGING.parent / "dist"
APP = DIST / "narratorjoe-bridge"


def platform_id() -> str:
    """Must match BridgeBundle.platformId() in the mod."""
    system = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    return f"{system}-{arch}"


def build() -> Path:
    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
            "--distpath", str(DIST), "--workpath", str(PACKAGING.parent / "build" / "pyinstaller"),
            str(PACKAGING / "narratorjoe-bridge.spec"),
        ],
        check=True,
    )
    return APP / ("narratorjoe-bridge.exe" if sys.platform == "win32" else "narratorjoe-bridge")


def self_test(exe: Path, models_dir: Path | None) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        data_dir = Path(tmp)
        if models_dir and models_dir.is_dir():
            shutil.copytree(models_dir, data_dir / "models")
        report = data_dir / "report.json"
        # A bare environment proves the build does not lean on the developer's Python or tools
        keep = ("SYSTEMROOT", "TEMP", "TMP", "HOME", "LANG")
        env = {k: v for k, v in os.environ.items() if k.upper() in keep}
        env["PATH"] = str(Path(env["SYSTEMROOT"]) / "System32") if sys.platform == "win32" else "/usr/bin:/bin"
        code = subprocess.run(
            [str(exe), "--data-dir", str(data_dir), "--self-test", str(report)], env=env, timeout=180
        ).returncode
        if not report.exists():
            log = data_dir / "bridge.log"
            sys.exit(f"Self-test crashed (exit {code}):\n{log.read_text('utf-8') if log.exists() else 'no log'}")
        result = json.loads(report.read_text("utf-8"))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if not result["ok"]:
            sys.exit("Self-test failed: the bundle is incomplete.")


def make_zip() -> Path:
    target = DIST / "bundle" / f"{platform_id()}.zip"
    shutil.rmtree(target.parent, ignore_errors=True)
    target.parent.mkdir(parents=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(p for p in APP.rglob("*") if p.is_file()):
            zf.write(path, path.relative_to(APP).as_posix())
    # The mod compares this ID to decide whether the installed bridge is current
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".id").write_text(digest[:16], encoding="ascii")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models-dir", type=Path, help="Voice models used to test real speech synthesis")
    args = parser.parse_args()
    self_test(build(), args.models_dir)
    bundle = make_zip()
    print(f"{bundle} ({bundle.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
