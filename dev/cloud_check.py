"""Portable offline checks. Do not require Steam or a private translation store."""
import os
from pathlib import Path
import subprocess
import sys
from lupa import lua51, luajit21
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
os.environ["DST_CLOUD_CHECK"]="1"
print("Cloud checks with Python", sys.version.split()[0], "Pillow", Image.__version__, flush=True)
subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"], check=True)
for engine in (lua51, luajit21):
    vm = engine.LuaRuntime(unpack_returned_tuples=True)
    vm.execute((ROOT / "tests/test_mod.lua").read_text("utf-8-sig"))
    print(engine.__name__, "mock client passed")
