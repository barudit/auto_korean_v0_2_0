"""Run from the repository root with Python 3.11+ during Cloud setup."""
import argparse
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv-cloud"
PY = ENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--neural", action="store_true", help="include CPU training tests")
    parser.add_argument("--runtime", action="store_true", help="include translation/OCR libraries without language packs")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        raise SystemExit("Cloud setup requires Python 3.11 or newer")
    if ENV.is_symlink() or (ENV.exists() and not (ENV / "pyvenv.cfg").is_file()):
        raise SystemExit("Refusing to change a non-venv path")
    if not PY.exists():
        venv.EnvBuilder(with_pip=True).create(ENV)
    def install(*packages):
        subprocess.run([str(PY), "-m", "pip", "install", "--disable-pip-version-check", *packages],
                       cwd=ROOT, check=True)
    install("-r", "dev/requirements-cloud.txt")
    if args.neural or args.runtime:
        install("--index-url", "https://download.pytorch.org/whl/cpu", "torch>=2.6,<3")
    if args.runtime:
        install("-r", "companion/requirements.txt")
    subprocess.run([str(PY), "-m", "pip", "check"], check=True)
    subprocess.run([str(PY), "-B", "dev/cloud_check.py"], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
