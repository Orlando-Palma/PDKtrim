#!/usr/bin/env python3
"""Builds install_pdktrim.py: tools/installer_base.py plus the program files embedded as text.

    python3 tools/build_installer.py

Run it after changing anything in src/ or MANUAL.txt, so the single-file installer stays in step.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = {                                   # name inside ~/.local/share/pdktrim : file in this repository
    "pdktrim.py": "src/pdktrim.py",
    "pdktrim.tcl": "src/pdktrim.tcl",
    "MANUAL.txt": "MANUAL.txt",
    "test_pdktrim.py": "src/test_pdktrim.py",
    "bin/pdktrim-ngspice": "src/bin/pdktrim-ngspice",
}


def main():
    out = (ROOT / "tools/installer_base.py").read_text().rstrip("\n") + "\n\n\nFILES = {\n"
    for name, path in FILES.items():
        out += f"    {name!r}: {(ROOT / path).read_text()!r},\n"
    out += "}\n\nif __name__ == \"__main__\":\n    main()\n"
    (ROOT / "install_pdktrim.py").write_text(out)
    print(f"Wrote {ROOT / 'install_pdktrim.py'}")


if __name__ == "__main__":
    main()
