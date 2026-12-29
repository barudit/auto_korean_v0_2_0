"""Keep every writable runtime/cache path inside the DST project."""
import os
from pathlib import Path
import sys

BUNDLE = Path(__file__).resolve().parent.parent
PROJECT = BUNDLE if os.environ.get("DST_CLOUD_CHECK")=="1" else next((p for p in BUNDLE.parents if (p / "AGENTS.md").is_file() and (p / "Upload").is_dir()), BUNDLE)
RUNTIME = PROJECT / "Testing Tool" / "auto_korean_runtime"
STORE = PROJECT / "Work Materials" / "Auto Korean"

def configure():
    locations = {
        "XDG_DATA_HOME": RUNTIME / "data",
        "XDG_CONFIG_HOME": RUNTIME / "config",
        "XDG_CACHE_HOME": RUNTIME / "cache",
        "ARGOS_PACKAGES_DIR": RUNTIME / "data" / "argos-translate" / "packages",
        "TEMP": RUNTIME / "temp", "TMP": RUNTIME / "temp",
        "PIP_CACHE_DIR": RUNTIME / "pip-cache",
        "STANZA_RESOURCES_DIR": RUNTIME / "stanza",
        "TORCH_HOME": RUNTIME / "torch",
    }
    for name, path in locations.items():
        path.mkdir(parents=True, exist_ok=True)
        os.environ[name] = str(path)
    STORE.mkdir(parents=True, exist_ok=True)
    os.environ["ARGOS_CHUNK_TYPE"] = "MINISBD"
    os.environ["ARGOS_MODEL_PROVIDER"] = "OPENNMT"
    os.environ["ARGOS_DEVICE_TYPE"] = "cpu"
    os.environ["OMP_NUM_THREADS"] = "2"
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.dont_write_bytecode = True
    return RUNTIME

configure()
