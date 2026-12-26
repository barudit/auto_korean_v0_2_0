"""Install official Argos language packages; prefer direct routes, else English pivot."""
from runtime_paths import configure
configure()
import argparse
import os

os.environ.setdefault("ARGOS_DEVICE_TYPE", "cpu")
os.environ.setdefault("OMP_NUM_THREADS", "2")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cjk", action="store_true", help="also install Chinese and Japanese routes")
    args = parser.parse_args()
    from argostranslate import package, translate
    available = []
    installed = {(p.from_code, p.to_code) for p in package.get_installed_packages() if hasattr(p, "from_code")}
    def install(fr, to):
        if (fr, to) in installed:
            print(f"Already installed: {fr} -> {to}")
            return
        if not available:
            package.update_package_index()
            available.extend(package.get_available_packages())
        choices = [p for p in available if getattr(p, "from_code", None) == fr and getattr(p, "to_code", None) == to]
        if not choices:
            raise RuntimeError(f"No official package: {fr} -> {to}")
        print(f"Downloading {fr} -> {to} ...", flush=True)
        package.install_from_path(choices[0].download())
        installed.add((fr, to))
    install("en", "ko")
    if args.cjk:
        for lang in ("zh", "ja"):
            if (lang, "ko") in installed or any(getattr(p, "from_code", None) == lang and getattr(p, "to_code", None) == "ko" for p in available):
                install(lang, "ko")
            else:
                install(lang, "en")
    # Warm up sentence splitting resources while connected to the internet.
    for lang, sample in [("en", "Crystal Lantern")] + ([("zh", "水晶灯"), ("ja", "水晶のランタン")] if args.cjk else []):
        print(f"Model warm-up {lang}:", translate.translate(sample, lang, "ko"), flush=True)

if __name__ == "__main__":
    main()
