"""Install an extracted Browsr download with the interpreter shipped in the ZIP."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import sys
import traceback

# The isolated embedded interpreter otherwise sees only its standard library and importer.
SETUP = Path(__file__).resolve().parent
sys.path.insert(0, str(SETUP))
from tools.install_windows import install


def message(text, flags):
    return ctypes.windll.user32.MessageBoxW(None, text, "Install Browsr", flags)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=Path(os.environ["LOCALAPPDATA"]) / "Browsr/Application")
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--shortcut", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    args.build = SETUP.parent / "runtime"
    if not args.quiet and message("Install Browsr for this Windows account?\n\nYou can open it from Start after installation.", 0x21) != 1:
        return 0
    try:
        inventory = json.loads((args.build / "browsr-runtime.json").read_bytes())
        install(args, packaged_inventory=inventory)
    except Exception as error:
        if args.quiet:
            if sys.stderr:
                traceback.print_exc()
        else:
            message(str(error), 0x10)
        return 1
    if not args.quiet:
        message("Browsr is installed. Open Start and select Browsr.", 0x40)
    return 0


if __name__ == "__main__":
    sys.exit(main())
