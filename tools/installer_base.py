#!/usr/bin/env python3
"""Installs PDKtrim and its menu in xschem.

    python3 install_pdktrim.py                         uses the xschemrc in this folder; if there is none, looks for one
    python3 install_pdktrim.py --xschemrc PATH         installs in that xschemrc
    python3 install_pdktrim.py --remove [--xschemrc PATH]

Copies the program to ~/.local/share/pdktrim and adds a marked block at the end of the xschemrc (after saving
xschemrc.before_pdktrim). If it finds the earlier prototype (menu "Recorte PDK"), it removes it. It does not touch
other blocks, the PDK or xschem. Your settings (pdktrim.conf) are kept when reinstalling.
"""
import argparse, os, re, shutil, stat, sys
from pathlib import Path

BEGIN, END = "# BEGIN PDKTRIM", "# END PDKTRIM"
OLD_BLOCK = ("# BEGIN RECORTE-PDK", "# END RECORTE-PDK")
DEST = Path.home() / ".local/share/pdktrim"
OLD_DIRS = [Path.home() / ".local/share/recorte-pdk", Path.home() / ".cache/recorte-pdk"]
LINK = Path.home() / ".local/bin/pdktrim-ngspice"
SKIP = {".git", ".volare", ".ciel", "mtpdk", "node_modules", ".cache", "doc", "share", "src", "libs.tech", "libs.ref"}


def candidates():
    out = []
    for root in dict.fromkeys([Path.cwd(), Path.home(), Path("/home/claude")]):
        if not root.is_dir():
            continue
        for d, subs, fs in os.walk(root):
            depth = len(Path(d).relative_to(root).parts)
            subs[:] = [] if depth >= 5 else [s for s in subs if s not in SKIP]
            p = Path(d) / "xschemrc"
            if "xschemrc" in fs and p.resolve() not in out:
                out.append(p.resolve())
    return out


def without_blocks(t):
    for a, b in ((BEGIN, END), OLD_BLOCK):
        t = re.sub(rf"\n?{re.escape(a)}.*?{re.escape(b)}\n?", "\n", t, flags=re.S)
    return t.rstrip("\n") + "\n"


def main():
    a = argparse.ArgumentParser(description="Installs PDKtrim and its xschem menu.")
    a.add_argument("--xschemrc", help="xschemrc to install in")
    a.add_argument("--remove", action="store_true", help="uninstall")
    a = a.parse_args()
    if a.xschemrc:
        c = [Path(a.xschemrc).expanduser().resolve()]
        if not c[0].is_file():
            sys.exit(f"{c[0]} does not exist")
    elif Path("xschemrc").is_file():
        c = [Path("xschemrc").resolve()]
    else:
        c = candidates()
        if a.remove:
            c = [p for p in c if BEGIN in p.read_text(errors="replace") or OLD_BLOCK[0] in p.read_text(errors="replace")]
    if not c:
        sys.exit("No xschemrc found. Give it with --xschemrc PATH.")
    if len(c) > 1 and not a.remove:
        print("Found several xschemrc files. Repeat with the one xschem uses when you open it "
              "(you can install in several):\n")
        for p in c:
            print(f"  python3 {Path(__file__).name} --xschemrc {p}")
        sys.exit(1)
    for v in OLD_DIRS:
        shutil.rmtree(v, ignore_errors=True)
    if a.remove:
        for p in c:
            p.write_text(without_blocks(p.read_text(errors="surrogateescape")), errors="surrogateescape")
            print(f"PDKtrim removed from {p}")
        if LINK.is_symlink() and str(DEST) in os.readlink(LINK):
            LINK.unlink()
        shutil.rmtree(DEST, ignore_errors=True)
        shutil.rmtree(Path.home() / ".cache/pdktrim", ignore_errors=True)
        print("If you installed it in another xschemrc, repeat with --xschemrc for that one.")
        return
    rc = c[0]
    (DEST / "bin").mkdir(parents=True, exist_ok=True)
    for old in ("MANUAL.txt.es", "prueba_pdktrim.py"):          # files of the Spanish version
        (DEST / old).unlink(missing_ok=True)
    for name, text in FILES.items():
        f = DEST / name
        f.write_text(text)
        if name.startswith("bin/"):
            f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    t = rc.read_text(errors="surrogateescape")
    if BEGIN not in t:
        shutil.copy(rc, rc.with_name("xschemrc.before_pdktrim"))
    block = f"""
{BEGIN}
if {{[file exists {{{DEST}/pdktrim.tcl}}]}} {{
  source {{{DEST}/pdktrim.tcl}}
  append user_startup_commands "\\n::pdktrim::menu\\n"
  after 500 {{::pdktrim::menu 40}}
}}
{END}
"""
    rc.write_text(without_blocks(t) + block, errors="surrogateescape")
    print(f"Done.\n  xschemrc: {rc}\n  program:  {DEST}\nClose and reopen xschem: the PDKtrim menu appears.")
