#!/usr/bin/env python3
"""test_pdktrim.py - PDKtrim test suite.

Criterion for every trimming test: the netlist with the full library and with the trimmed one must give the same
printed values, in every digit, and the same data files (.raw, wrdata), byte by byte except for the date. For Monte
Carlo the samples must also vary (otherwise the test does not exercise the random draws).

    python3 test_pdktrim.py                        everything it finds
    python3 test_pdktrim.py --detect               only show what it found
    python3 test_pdktrim.py --synthetic-only       only the synthetic PDK (seconds)
    python3 test_pdktrim.py --netlist PATH         add a netlist of yours (simulated in its folder, as xschem does)

Options: --ngspice PATH (repeatable) --sky130 PATH (repeatable) --gf180 PATH --ihp PATH
         --osdi FOLDER --binned PATH --with-binned --root FOLDER --pdktrim PATH

States: PASS; FAIL (a PDKtrim error); INVALID (the full library does not simulate, nothing to compare);
SKIPPED (something needed is missing). Exits with code 1 if anything FAILs. Everything is written to pdktrim_tests/.
"""
import argparse, os, re, shutil, subprocess, sys, time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
VALUE = re.compile(r"(?m)^\s*(\S+)\s*=\s*([-+]?\d[\d.]*(?:e[-+]?\d+)?)")
DATA = (".raw", ".data", ".txt", ".csv", ".dat")
ROOTS = [os.environ.get("PDK_ROOT"), "~/mtpdk", "~/.volare", "~/.ciel", "~/sky130_fd_pr_actual", "~/pdk",
         "/usr/local/share/pdk", "/usr/share/pdk", "/home/claude/mtpdk"]
INI_PDK = "set ngbehavior=hsa\nset ng_nomodcheck\nset no_auto_braces\n"
OUT = Path.cwd() / "pdktrim_tests"
R = []                                   # (block, test, ngspice, state, detail)


# ------------------------------------------------------------------------------------------------- helpers
def version(ng):
    try:
        t = subprocess.run([ng, "-v"], capture_output=True, text=True, errors="replace", timeout=30)
        m = re.search(r"ngspice-(\S+)", t.stdout + t.stderr)
        return m.group(1).rstrip(":,") if m else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def num_version(v):
    m = re.match(r"(\d+)", v or "")
    return int(m.group(1)) if m else 0


VARIABLE = re.compile(r"(?i)time|elapsed|memory|date|cpu|seconds|ngspice-\d|circuit:|note:|reference value|"
                      r"pdktrim|\.spice|\.lib|/")
NUMBER = re.compile(r"[-+]?\d+\.?\d*(?:e[-+]?\d+)?", re.I)


def values(text):
    """'name = number' values; if there are none, the lines with numbers (echo, tables), without times or paths."""
    v = VALUE.findall(text)
    if v:
        return v
    return [("line", " ".join(l.split())) for l in text.splitlines()
            if NUMBER.search(l) and not VARIABLE.search(l) and not l.lstrip().lower().startswith("warning")]


def data_files(d):
    return {p: p.stat().st_mtime_ns for p in d.iterdir() if p.is_file() and p.suffix.lower() in DATA}


def sim(ng, net, timeout=1800):
    """Runs ngspice -b; returns (values, data, output, code). Reads (and for -r, deletes) the new data files."""
    d = net.parent
    before = data_files(d)
    cmd = [ng, "-b", net.name]
    if not re.search(r"(?im)^\s*\.control", net.read_text(errors="replace")):
        cmd[2:2] = ["-r", "test_no_control.raw"]
    try:
        r = subprocess.run(cmd, cwd=d, capture_output=True, text=True, errors="replace", timeout=timeout,
                           stdin=subprocess.DEVNULL)
        out, rc = r.stdout + "\n" + r.stderr, r.returncode
    except subprocess.TimeoutExpired:
        out, rc = "timed out", -1
    data = {}
    for p, mt in data_files(d).items():
        if before.get(p) != mt:
            b = p.read_bytes()
            data[p.name] = re.sub(rb"(?m)^Date:.*$", b"", b[:4000]) + b[4000:]
            if p.name == "test_no_control.raw":
                p.unlink()
    return values(r.stdout if rc != -1 else ""), data, out, rc


def errors(out, n=2):
    if "; sign expected" in out:
        return ("the PDK has .param lines with AGAUSS outside braces, which ngspice-48 rejects (known issue of "
                "SKY130 before 26 Oct 2026; use ngspice-47 or a current SKY130)")
    m = re.search(r"Too many parameters for subcircuit type \S+|Undefined parameter \[\w+\]", out)
    if m:
        return m.group(0)
    l = [x.strip() for x in out.splitlines() if re.search(r"error|rror:|fatal|not found|unknown", x, re.I)]
    return " | ".join(l[:n]) if l else out.strip().splitlines()[-1][:200] if out.strip() else "no output"


def pdktrim(*args, env=None):
    e = dict(os.environ, **(env or {}))
    r = subprocess.run([sys.executable, str(PDKTRIM), *map(str, args)], capture_output=True, text=True,
                       errors="replace", env=e, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


def trim(net, ng, cache):
    rc, out = pdktrim(net, "--ngspice", ng, "--cache", cache)
    m = re.search(r"(?m)^netlist:\s*(.+)$", out)
    return rc, out, (Path(m.group(1).strip()) if m and rc == 0 else None)


def models_of(out):
    return Path(re.search(r"(?m)^models:\s*(.+)$", out).group(1).strip())


def note(block, test, ngl, state, detail=""):
    R.append((block, test, ngl, state, detail))
    print(f"  [{state:7s}] {test:46s} {detail}"[:220], flush=True)


def compare_net(block, test, ng, ngl, net, cache, mc=False, minimum=1, check=None):
    """Full against trimmed. check(trimmed_model_text) -> error message or None."""
    t0 = time.perf_counter()
    v1, d1, o1, rc1 = sim(ng, net)
    tc = time.perf_counter() - t0
    if rc1:
        return note(block, test, ngl, "INVALID", "the full library does not simulate: " + errors(o1))
    if len(v1) < minimum and not d1:
        return note(block, test, ngl, "INVALID", "the full library simulated but printed no numbers and wrote no "
                    "data files (.raw, .txt, .data, .csv, .dat): nothing to compare")
    rc, o, f = trim(net, ng, cache)
    if not f:
        return note(block, test, ngl, "FAIL", "not trimmed: " + o.strip().splitlines()[0][:160])
    t0 = time.perf_counter()
    v2, d2, o2, rc2 = sim(ng, f)
    tr = time.perf_counter() - t0
    kb = re.search(r"size\s+(\d+) kB -> (\d+) kB", o)
    kb = f"{kb.group(1)}->{kb.group(2)} kB" if kb else ""
    if rc2:
        return note(block, test, ngl, "FAIL", "the trimmed library does not simulate: " + errors(o2))
    dif = [i for i, (a, b) in enumerate(zip(v1, v2)) if a != b]
    bad = sorted(k for k in d1.keys() | d2.keys() if d1.get(k) != d2.get(k))
    if len(v1) != len(v2) or dif or bad:
        det = f"{len(v1)} vs {len(v2)} values"
        if dif:
            det += f"; first difference: {v1[dif[0]]} vs {v2[dif[0]]}"
        if bad:
            det += f"; different files: {', '.join(bad)}"
        return note(block, test, ngl, "FAIL", det)
    extra = ""
    if mc:
        var, _ = Counter(k for k, _ in v1).most_common(1)[0] if v1 else ("?", 0)
        m = [x for k, x in v1 if k == var]
        if len(set(m)) < 2:
            return note(block, test, ngl, "INVALID", f"the Monte Carlo does not vary ({len(m)} equal samples of {var})")
        extra = f"; {len(m)} samples, {len(set(m))} distinct"
    if check:
        msg = check(models_of(o).read_text(errors="replace"))
        if msg:
            return note(block, test, ngl, "FAIL", msg)
    note(block, test, ngl, "PASS", f"{len(v1)} values, {len(d1)} files{extra}; {kb}; {tc:.2f}->{tr:.2f} s")


def folder(block):
    return OUT / re.sub(r"\W+", "_", block).strip("_")


def case(block, name, text, ini="* test .spiceinit (isolates the one in your HOME)\n", files=None):
    d = folder(block) / re.sub(r"\W+", "_", name).strip("_")
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    if ini is not None:
        (d / ".spiceinit").write_text(ini)
    for n, t in (files or {}).items():
        (d / n).write_text(t)
    f = d / "tb.spice"
    f.write_text(text)
    return f


def ctl(body):
    return f".control\nset numdgt=12\n{body}\n.endc\n.end\n"


def mc_ctl(n, show="print v(out)"):
    return ctl(f"setseed 7\nreset\nlet k=0\ndowhile k<{n}\nop\n{show}\nreset\nlet k=k+1\nend")


# ----------------------------------------------------------------------------------------------- synthetic PDK
PARAMS = """* mini PDK parameters
.param toxe_n=4.1e-9 toxe_p=4.2e-9
.param vth_n={0.45+corner_vth}
.param vth_p={-0.45-corner_vth}
.param wmin_pdk=0.42
.param mm_vth_n={agauss(0,0.01,1)}
.param mm_other={agauss(0,0.03,1)}
.param mm_vth_p={agauss(0,0.012,1)}
.param mm_r={agauss(0,0.02,1)}
.param dvt_other={mm_other*2}
.param r_sheet=1000
.param r_sheet_unused=50
.param never_used=123
"""
MODELS = """* mini PDK models (nch has two bins by L)
.model nch.1 nmos level=14 version=4.8 lmin=0.15e-6 lmax=1e-6 wmin=0.1e-6 wmax=100e-6 vth0={vth_n} toxe={toxe_n}
.model nch.2 nmos level=14 version=4.8 lmin=1e-6 lmax=100e-6 wmin=0.1e-6 wmax=100e-6 vth0={vth_n+0.02} toxe={toxe_n}
.model pch.1 pmos level=14 version=4.8 lmin=0.15e-6 lmax=100e-6 wmin=0.1e-6 wmax=100e-6 vth0={vth_p} toxe={toxe_p}
.model nch_hv.1 nmos level=14 version=4.8 lmin=0.5e-6 lmax=100e-6 wmin=0.1e-6 wmax=100e-6 vth0=0.7
.model rpoly_mod r rsh={r_sheet}
.model runused_mod r rsh={r_sheet_unused}
"""
CELLS = """* mini PDK cells
.func vth_mm(w,l,s) {s*mm_switch/sqrt(w*l)}
.subckt nfet d g s b w=1 l=1 mult=1
.param dvt={mm_switch*mm_vth_n/sqrt(w*l)}
M0 d g s b nch w={w*1e-6} l={l*1e-6} delvto={dvt} m={mult}
.ends nfet
.subckt pfet d g s b w=1 l=1 mult=1
M0 d g s b pch w={w*1e-6} l={l*1e-6} delvto={vth_mm(w,l,mm_vth_p)} m={mult}
.ends pfet
.subckt nfet_stack d g s b w=1 l=1
X1 d g m b nfet w={w} l={l}
X2 m g s b nfet w={w} l={l}
.ends nfet_stack
.subckt res_poly a b w=1 l=10
R0 a b rpoly_mod w={w*1e-6} l={l*1e-6*(1+mm_switch*mm_r)}
.ends res_poly
.subckt nfet_hv d g s b w=1 l=1
M0 d g s b nch_hv w={w*1e-6} l={l*1e-6} delvto={dvt_other}
.ends nfet_hv
.subckt res_unused a b
R0 a b runused_mod w=1e-6 l=1e-6
.ends res_unused
"""
DIODES = """* mini PDK diodes
.model dmod d is=1e-14 n=1.05 rs=10
.model dunused d is=1e-15
.subckt diode a c area=1
D0 a c dmod area={area}
.ends diode
"""
LIB = """* PDKtrim test mini PDK
.lib tt
.param mm_switch=0
.param corner_vth=0
.include params.spice
.include models.spice
.include cells.spice
.endl tt

.lib ss
.param mm_switch=0
.param corner_vth=0.05
.include params.spice
.include models.spice
.include cells.spice
.endl ss

.lib tt_mm
.param mm_switch=1
.param corner_vth=0
.include params.spice
.include models.spice
.include cells.spice
.endl tt_mm

.lib dio
.include diodes.spice
.endl dio
"""
BROKEN = "* broken library: includes a file that does not exist\n.lib broken\n.include missing.spice\n.endl broken\n"
INV = """Vdd vdd 0 1.8
Vin in 0 dc 0.9 ac 1 pulse(0 1.8 1n 0.2n 0.2n 4n 10n)
X1 out in 0 0 nfet w=1 l=0.5
X2 out in vdd vdd pfet w=2 l=0.5
Cl out 0 10f
"""


def mini_pdk(d):
    d.mkdir(parents=True, exist_ok=True)
    for n, t in (("minipdk.lib", LIB), ("params.spice", PARAMS), ("models.spice", MODELS),
                 ("cells.spice", CELLS), ("diodes.spice", DIODES), ("broken.lib", BROKEN)):
        (d / n).write_text(t)
    return d / "minipdk.lib"


def unused_removed(txt):
    t = txt.lower()
    missing = [n for n in ("mm_other", "nch.1", "nch.2", "pch.1") if n not in t]
    extra = [n for n in ("nch_hv", "runused_mod", "res_unused", "never_used", "r_sheet_unused", "nfet_hv")
             if re.search(rf"\b{re.escape(n)}\b", t)]
    if missing:
        return "missing from the trimmed library: " + ", ".join(missing)
    if extra:
        return "unused items were not trimmed: " + ", ".join(extra)
    return None


def synthetic(ng, ngl):
    B = "1 Synthetic PDK"
    print(f"\n== {B}  ({ngl})")
    pdk = mini_pdk(OUT / "synthetic_pdk")
    lib = pdk
    cache = OUT / "cache"
    T = lambda n, t, **k: case(B, f"{n}_{ngl}", t, **k)
    C = lambda n, net, **k: compare_net(B, n, ng, ngl, net, cache, **k)
    C("S1 basic op; removes what is unused", T("s1", f'* S1\n.lib "{lib}" tt\n{INV}' + ctl("op\nprint v(out)\nprint i(vdd)")),
      minimum=2, check=unused_removed)
    C("S2 bins: two L values pick two models", T("s2", f"* S2\n.lib {lib} tt\nV1 d1 0 1\nV2 d2 0 1\nVg g 0 0.9\n"
      "X1 d1 g 0 0 nfet w=1 l=0.5\nX2 d2 g 0 0 nfet w=1 l=2\n" + ctl("op\nprint i(v1)\nprint i(v2)")), minimum=2)
    C("S3 mismatch Monte Carlo (tt_mm)", T("s3", f"* S3\n.lib {lib} tt_mm\n{INV}" + mc_ctl(30)), mc=True, minimum=30)
    C("S4 user .param overrides the PDK", T("s4", f"* S4\n.lib {lib} tt\n.param mm_switch=1\n{INV}" + mc_ctl(20)),
      mc=True, minimum=20)
    C("S5 user .param uses a PDK .param", T("s5", f"* S5\n.lib {lib} tt\n.param wn={{wmin_pdk*4}}\n"
      + INV.replace("nfet w=1", "nfet w={wn}") + ctl("op\nprint v(out)")))
    C("S6 hierarchy: own cell and nested cell", T("s6", f"* S6\n.lib {lib} tt\n.subckt user_cell o i v\n"
      "X1 o i 0 0 nfet_stack w=1 l=0.5\nX2 o i v v pfet w=2 l=0.5\n.ends\nVdd vdd 0 1.8\nVin in 0 0.9\n"
      "Xc out in vdd user_cell\n" + ctl("op\nprint v(out)")))
    C("S7 two .lib sections (tt + dio)", T("s7", f"* S7\n.lib {lib} tt\n.lib {lib} dio\n{INV}Xd1 0 out diode area=2\n"
      "Vd dn 0 0.6\nXd2 dn 0 diode\nXr out 0 res_poly w=1 l=20\n" + ctl("op\nprint v(out)\nprint i(vd)")), minimum=2)
    ext = ("* test extracted netlist\n.subckt inv_ext out in vdd vss\nRg in gi 12\nX1 out gi vss vss nfet w=1 l=0.5\n"
           "X2 out gi vdd vdd pfet w=2 l=0.5\nC1 out vss 1.5f\nC2 gi vss 0.8f\n.ends inv_ext\n")
    C("S8 post-layout: .include of an extracted", T("s8", f"* S8\n.lib {lib} tt\n.include extracted.spice\nVdd vdd 0 1.8\n"
      "Vin in 0 pulse(0 1.8 1n 0.2n 0.2n 4n 10n)\nXi out in vdd 0 inv_ext\nCl out 0 5f\n"
      + ctl("tran 10p 12n\nmeas tran tpd trig v(in) val=0.9 rise=1 targ v(out) val=0.9 fall=1\nwrite s8.raw v(out)"),
      files={"extracted.spice": ext}))
    C("S9 op, dc, ac, noise and tran with .raw", T("s9", f"* S9\n.lib {lib} tt\n{INV}" + ctl(
      "op\nprint v(out)\ndc vin 0 1.8 0.05\nwrite s9_dc.raw v(out)\nac dec 10 1k 10g\nmeas ac g1 find vdb(out) at=1meg\n"
      "write s9_ac.raw v(out)\nnoise v(out) vin dec 10 1k 1g\nprint onoise_total\ntran 10p 20n\nwrite s9_tran.raw v(out)\n"
      "wrdata s9_tran.txt v(out)")), minimum=3)
    C("S10 another corner (ss)", T("s10", f"* S10\n.lib {lib} ss\n{INV}" + ctl("op\nprint v(out)")))
    C("S11 path through .spiceinit sourcepath", T("s11", f"* S11\n.lib minipdk.lib tt\n{INV}" + ctl("op\nprint v(out)"),
      ini=f"setcs sourcepath = ( $sourcepath {pdk.parent} )\n"))
    C("S12 upper-case .LIB, single quotes", T("s12", f"* S12\n.LIB '{lib}' TT\n{INV}" + ctl("op\nprint v(out)")))

    # ---- fallback: must not trim, and --run must simulate the original
    B2 = "2 Fallback, cache and wrapper"
    print(f"\n== {B2}  ({ngl})")
    T2 = lambda n, t, **k: case(B2, f"{n}_{ngl}", t, **k)

    def refuses(name, net, phrase, run=True):
        rc, out, f = trim(net, ng, cache)
        if rc == 0 or phrase.lower() not in out.lower():
            return note(B2, name, ngl, "FAIL", f"expected a refusal with '{phrase}': " + out.strip()[:150])
        if not run:
            return note(B2, name, ngl, "PASS", "refuses: " + out.strip().splitlines()[0][:110])
        v1, d1, _, rc1 = sim(ng, net)
        r2 = subprocess.run([sys.executable, str(PDKTRIM), "--ngspice", ng, "--run", "--", "-b", net.name],
                            cwd=net.parent, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
        v2 = VALUE.findall(r2.stdout)
        if "not trimmed" not in r2.stderr or v1 != v2 or not v1:
            return note(B2, name, ngl, "FAIL", f"--run did not simulate the original the same ({len(v1)} and {len(v2)} values)")
        note(B2, name, ngl, "PASS", f"refuses and --run simulates the original ({len(v1)} equal values)")

    refuses("R1 no .lib", T2("r1", "* R1\nV1 a 0 1\nR1 a 0 1k\n" + ctl("op\nprint i(v1)")), "has no .lib")
    (folder(B2) / "common").mkdir(parents=True, exist_ok=True)
    (folder(B2) / "common" / "with_lib.spice").write_text(f".lib {lib} tt\n")
    refuses("R2 an .include loads its own .lib", T2("r2", f"* R2\n.lib {lib} tt\n.include ../common/with_lib.spice\n"
            f"{INV}" + ctl("op\nprint v(out)")), "loads its own library", run=False)
    s1 = case(B2, f"r3_{ngl}", f"* R3\n.lib {lib} tt\n{INV}" + ctl("op\nprint v(out)"))
    _, _, f = trim(s1, ng, cache)
    if f:
        refuses("R3 netlist already trimmed", f, "already uses a trimmed library")
    else:
        note(B2, "R3 netlist already trimmed", ngl, "FAIL", "could not prepare the trimmed netlist")
    refuses("R4 device without a definition", T2("r4", f"* R4\n.lib {lib} tt\nVdd vdd 0 1.8\n"
            "X1 vdd vdd 0 0 nfet_that_does_not_exist w=1 l=1\n" + ctl("op\nprint i(vdd)")),
            "Could not find the definition", run=False)
    refuses("R5 incomplete PDK (missing include)", T2("r5", f"* R5\n.lib {lib.parent / 'broken.lib'} broken\nV1 a 0 1\n"
            "R1 a 0 1k\n" + ctl("op\nprint i(v1)")), "a file the library includes is missing", run=False)

    # ---- cache
    c2 = folder(B2) / ("cache_" + re.sub(r"\W+", "_", ngl))
    shutil.rmtree(c2, ignore_errors=True)
    pdk2 = mini_pdk(folder(B2) / ("pdk_copy_" + re.sub(r"\W+", "_", ngl)))
    net = case(B2, f"c1_{ngl}", f"* C1\n.lib {pdk2} tt\n{INV}" + ctl("op\nprint v(out)"))
    trim(net, ng, c2)
    libs = list(c2.glob("*.lib"))
    if len(libs) != 1:
        note(B2, "C1 the cache is used", ngl, "FAIL", f"expected 1 library in the cache, found {len(libs)}")
    else:
        libs[0].write_text(libs[0].read_text() + "\n.param pdktrim_cache_mark={0*agauss(0,1,1)}\n")
        _, out, f = trim(net, ng, c2)
        ok = f and "pdktrim_cache_mark" in models_of(out).read_text()
        note(B2, "C1 the cache is used", ngl, "PASS" if ok else "FAIL",
             "the second time it read the cache" if ok else "the second time it did not read the cache")
    p = pdk2.parent / "params.spice"
    p.write_text(p.read_text().replace("toxe_n=4.1e-9", "toxe_n=3.3e-9"))
    os.utime(p, ns=(time.time_ns(), time.time_ns() + 2_000_000_000))
    _, out, f = trim(net, ng, c2)
    txt = models_of(out).read_text() if f else ""
    if "3.3e-9" in txt and "pdktrim_cache_mark" not in txt:
        compare_net(B2, "C2 a PDK change invalidates the cache", ng, ngl, net, c2)
    else:
        note(B2, "C2 a PDK change invalidates the cache", ngl, "FAIL", "the trimmed library did not take the PDK change")

    # ---- wrapper and command-line options
    e = case(B2, f"e1_{ngl}", f"* E1 without .control\n.lib {lib} tt\n{INV}.tran 10p 12n\n"
             ".meas tran tpd trig v(in) val=0.9 rise=1 targ v(out) val=0.9 fall=1\n.end\n")
    a = subprocess.run([ng, "-b", "-r", "e1.raw", "tb.spice"], cwd=e.parent, capture_output=True, text=True,
                       errors="replace", stdin=subprocess.DEVNULL)
    raw1 = re.sub(rb"(?m)^Date:.*$", b"", (e.parent / "e1.raw").read_bytes()) if (e.parent / "e1.raw").exists() else b""
    b = subprocess.run([sys.executable, str(PDKTRIM), "--ngspice", ng, "--run", "--", "-b", "-r", "e1.raw", "tb.spice"],
                       cwd=e.parent, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL,
                       env=dict(os.environ, PDKTRIM_CACHE=str(cache)))
    raw2 = re.sub(rb"(?m)^Date:.*$", b"", (e.parent / "e1.raw").read_bytes()) if (e.parent / "e1.raw").exists() else b""
    v1, v2 = VALUE.findall(a.stdout), VALUE.findall(b.stdout)
    ok = "trimmed models" in b.stderr and v1 and v1 == v2 and raw1 and raw1 == raw2
    note(B2, "E1 --run (wrapper) with -b -r", ngl, "PASS" if ok else "FAIL",
         f"trimmed, and {len(v1)} values and the .raw are identical" if ok else
         f"values {len(v1)}/{len(v2)}, identical raw: {raw1 == raw2}; {b.stderr.strip()[:120]}")
    rc, out = pdktrim(s1, "--compare", "--estimate", "10", "--ngspice", ng, "--cache", cache)
    note(B2, "E2 --compare (4 runs)", ngl, "PASS" if rc == 0 and "IDENTICAL" in out else "FAIL",
         "IDENTICAL" if rc == 0 and "IDENTICAL" in out else out.strip()[-150:])
    rc, out = pdktrim(s1, "--review", "--ngspice", ng, "--cache", cache)
    note(B2, "E3 --review", ngl, "PASS" if rc == 0 and "Trimmed netlist" in out else "FAIL", "" if rc == 0 else out[-150:])
    rc, out = pdktrim("--cache-list", "--cache", cache)
    note(B2, "E4 --cache-list", ngl, "PASS" if rc == 0 and "valid" in out else "FAIL", "" if rc == 0 else out[-150:])


# ------------------------------------------------------------------------------------------------ real PDKs
def ota(n, p, w, l, vdd, vcm, libs, control, extra=""):
    return f"""* 5-transistor OTA
{libs}
{extra}Vdd vdd 0 {vdd}
Vip ip 0 dc {vcm} ac 1
Ib vdd nb 10u
xm0 nb nb 0 0 {n[0]} {w.format(4)} {l} {n[1]}
xm5 t nb 0 0 {n[0]} {w.format(8)} {l} {n[1]}
xm1 a ip t 0 {n[0]} {w.format(10)} {l} {n[1]}
xm2 out out t 0 {n[0]} {w.format(10)} {l} {n[1]}
xm3 a a vdd vdd {p[0]} {w.format(8)} {l} {p[1]}
xm4 out a vdd vdd {p[0]} {w.format(8)} {l} {p[1]}
Cl out 0 1p
""" + control


def ports(root, subckt):
    """Number of terminals of a PDK subcircuit (it changes between versions)."""
    pat = re.compile(rf"(?im)^\s*\.subckt\s+{re.escape(subckt)}\s+(.*)$")
    for f in root.rglob("*.spice"):
        m = pat.search(f.read_text(errors="replace"))
        if m:
            return len([t for t in m.group(1).split() if "=" not in t])
    return 0


def sky130(ng, ngl, lib, label, binned=False):
    B = f"3 {label}"
    print(f"\n== {B}  ({ngl})\n   {lib}")
    cache = OUT / "cache"
    T = lambda n, t: case(B, f"{n}_{ngl}", t, ini=INI_PDK)
    C = lambda n, net, **k: compare_net(B, n, ng, ngl, net, cache, **k)
    nf, pf = ("sky130_fd_pr__nfet_01v8", ""), ("sky130_fd_pr__pfet_01v8", "")
    MC = lambda n: mc_ctl(n, "let vos=v(out)-v(ip)\nprint vos")
    if binned:
        C("B1 OTA, op + ac", T("b1", ota(nf, pf, "w={}", "l=1", 1.8, 0.9, f'.lib "{lib}" tt',
          ctl("op\nprint v(out)\nac dec 10 1 1g\nmeas ac f3db when vdb(out)=-3"))), minimum=2)
        C("B2 mismatch Monte Carlo (tt_mm), 10", T("b2", ota(nf, pf, "w={}", "l=1", 1.8, 0.9, f'.lib "{lib}" tt_mm', MC(10))),
          mc=True, minimum=10)
        return
    dev = f"""* SKY130, device families
.lib "{lib}" tt
.param m=1
Vdd vdd 0 1.8
Vg g 0 0.9
Vn1 vdd dn1 0
Vn2 vdd dn2 0
Vp1 dp1 0 0
Vh vdd dh 0
XMn1 dn1 g 0 0 sky130_fd_pr__nfet_01v8 L=0.15 W=1 nf=1
XMn2 dn2 g 0 0 sky130_fd_pr__nfet_01v8_lvt L=0.35 W=1 nf=2
XMp1 dp1 g vdd vdd sky130_fd_pr__pfet_01v8_hvt L=0.35 W=2 nf=1
XMh dh g 0 0 sky130_fd_pr__nfet_g5v0d10v5 L=0.5 W=1 nf=1
Vr vdd rr 0
XR1 rr 0 0 sky130_fd_pr__res_high_po W=0.35 L=5
Iq 0 qe 10u
XQ1 0 0 qe {"0 " if ports(lib.parent, "sky130_fd_pr__pnp_05v5_W3p40L3p40") == 4 else ""}sky130_fd_pr__pnp_05v5_W3p40L3p40
Vd dd 0 -1
XD1 0 dd sky130_fd_pr__diode_pw2nd_05v5 area=1 perim=4
Vac in 0 dc 0 ac 1
Rs in cc 1k
XC1 cc 0 sky130_fd_pr__cap_mim_m3_1 W=10 L=10
"""
    C("K1 FET (01v8, lvt, hvt, 5V), res, pnp, diode, MIM", T("k1", dev + ctl(
      "op\nprint i(vn1)\nprint i(vn2)\nprint i(vp1)\nprint i(vh)\nprint i(vr)\nprint v(qe)\nprint i(vd)\n"
      "ac dec 10 1k 10g\nmeas ac fc when vdb(cc)=-3\nwrite k1_ac.raw v(cc)")), minimum=8)
    C("K2 OTA, op + ac + tran with .raw", T("k2", ota(nf, pf, "w={}", "l=1", 1.8, 0.9, f'.lib "{lib}" tt', ctl(
      "op\nprint v(out)\nac dec 10 1 1g\nmeas ac f3db when vdb(out)=-3\nwrite k2_ac.raw v(out)\n"
      "tran 50n 5u\nwrite k2_tran.raw v(out)")).replace("Vip ip 0 dc 0.9 ac 1", "Vip ip 0 dc 0.9 ac 1 pulse(0.88 0.92 1u 1n 1n 2u 4u)")),
      minimum=2)
    C("K3 mismatch Monte Carlo (tt_mm), 20", T("k3", ota(nf, pf, "w={}", "l=1", 1.8, 0.9, f'.lib "{lib}" tt_mm', MC(20))),
      mc=True, minimum=20)
    C("K4 process Monte Carlo (mc), 20", T("k4", ota(nf, pf, "w={}", "l=1", 1.8, 0.9, f'.lib "{lib}" mc', MC(20))),
      mc=True, minimum=20)
    C("K5 tt + user .param mc_mm_switch=1", T("k5", ota(nf, pf, "w={}", "l=1", 1.8, 0.9, f'.lib "{lib}" tt', MC(20),
      extra=".param mc_mm_switch=1\n")), mc=True, minimum=20)
    C("K6 ss corner at 85 C", T("k6", ota(nf, pf, "w={}", "l=1", 1.8, 0.9, f'.lib "{lib}" ss', ctl("op\nprint v(out)"),
      extra=".temp 85\n")))


def gf180(ng, ngl, lib):
    B = "4 GF180MCU"
    print(f"\n== {B}  ({ngl})\n   {lib}")
    g, cache = lib.parent, OUT / "cache"
    dfile = g / ("design" + lib.suffix)          # repository: .spice; open_pdks install: .ngspice
    design = dfile.read_text(errors="replace")
    mm = re.sub(r"(?im)^(\.param\s+sw_stat_mismatch\s*=\s*)\d", r"\g<1>1", design)
    secs = ["typical", "bjt_typical", "diode_typical", "res_typical", "mimcap_typical"]
    L = lambda s, d: f'.include "{d}"\n' + "\n".join(f'.lib "{lib}" {x}' for x in s)
    T = lambda n, t, **k: case(B, f"{n}_{ngl}", t, ini=INI_PDK, **k)
    C = lambda n, net, **k: compare_net(B, n, ng, ngl, net, cache, **k)
    C("G1 3V3 and 6V0 FET (M and X), poly, pnp, diode, MIM", T("g1", f"""* GF180, families
{L(secs, dfile)}
Vdd vdd 0 3.3
Vg g 0 1.5
Vn1 vdd dn1 0
Vp1 dp1 0 0
Vh vdd dh 0
M1 dn1 g 0 0 nfet_03v3 w=1u l=0.5u
XM2 dp1 g vdd vdd pfet_03v3 w=2u l=0.5u
M3 dh g 0 0 nfet_06v0 w=1u l=1u
Vr vdd rr 0
XR1 rr 0 0 ppolyf_u r_width=1e-6 r_length=10e-6
Iq 0 qe 10u
XQ1 0 0 qe pnp_10p00x10p00
Vd dd 0 -1
D1 0 dd diode_nd2ps_03v3 area=1e-12 pj=4e-6
Vac in 0 dc 0 ac 1
Rs in cc 1k
XC1 cc 0 cap_mim_2f0_m4m5_noshield c_width=10e-6 c_length=10e-6
""" + ctl("op\nprint i(vn1)\nprint i(vp1)\nprint i(vh)\nprint i(vr)\nprint v(qe)\nprint i(vd)\n"
          "ac dec 10 1k 10g\nmeas ac fc when vdb(cc)=-3\nwrite g1_ac.raw v(cc)")), minimum=7)
    C("G2 OTA, op + ac", T("g2", ota(("nfet_03v3", ""), ("pfet_03v3", ""), "w={}u", "l=1u", 3.3, 1.5, L(["typical"], dfile),
      ctl("op\nprint v(out)\nac dec 10 1 1g\nmeas ac f3db when vdb(out)=-3"))), minimum=2)
    C("G3 mismatch Monte Carlo, 20", T("g3", ota(("nfet_03v3", ""), ("pfet_03v3", ""), "w={}u", "l=1u", 3.3, 1.5,
      L(["typical"], "design_mm.spice"), mc_ctl(20, "let vos=v(out)-v(ip)\nprint vos")), files={"design_mm.spice": mm}),
      mc=True, minimum=20)


def ihp(ng, ngl, lib, osdi):
    B = "5 IHP SG13G2"
    print(f"\n== {B}  ({ngl})\n   {lib.parent}")
    m, cache = lib.parent, OUT / "cache"
    sp = f"setcs sourcepath = ( $sourcepath {m} )\n"
    T = lambda n, t, ini=INI_PDK + sp: case(B, f"{n}_{ngl}", t, ini=ini)
    C = lambda n, net, **k: compare_net(B, n, ng, ngl, net, cache, **k)
    C("I1 HBT, MIM and diode (libs via sourcepath)", T("i1", """* IHP, HBT MIM diode
.lib cornerHBT.lib hbt_typ
.lib cornerCAP.lib cap_typ
.lib cornerDIO.lib dio_tt
Vcc vdd 0 1.2
Vb b 0 0.85
Rc vdd c 500
XQ1 c b 0 0 npn13G2 Nx=1
Vd dd 0 -1
XD1 0 dd dantenna l=780n w=780n
Vac in 0 dc 0 ac 1
Rs in cc 1k
XC1 cc 0 cap_cmim w=10u l=10u
""" + ctl("op\nprint v(c)\nprint i(vd)\nac dec 10 1k 10g\nmeas ac fc when vdb(cc)=-3\nwrite i1_ac.raw v(cc)")), minimum=3)
    C("I2 HBT Monte Carlo (hbt_typ_stat), 20", T("i2", "* IHP HBT MC\n.lib cornerHBT.lib hbt_typ_stat\nVcc vdd 0 1.2\n"
      "Vb b 0 0.85\nRc vdd out 500\nXQ1 out b 0 0 npn13G2 Nx=1\n" + mc_ctl(20)), mc=True, minimum=20)
    if not osdi:
        return note(B, "I3 MOS and rppd (PSP103, R3 via OSDI)", ngl, "SKIPPED", "psp103.osdi not found (use --osdi)")
    o = "".join(f"osdi '{osdi / x}'\n" for x in ("psp103.osdi", "psp103_nqs.osdi", "r3_cmc.osdi", "mosvar.osdi")
                if (osdi / x).exists())
    libs = "\n".join(f".lib {f} {s}" for f, s in (("cornerMOSlv.lib", "mos_tt_mismatch"), ("cornerRES.lib", "res_typ")))
    C("I3 MOS mismatch + rppd, 20", T("i3", ota(("sg13_lv_nmos", "ng=1 mm_ok=1"), ("sg13_lv_pmos", "ng=1 mm_ok=1"), "w={}u",
      "l=1u", 1.2, 0.8, libs, mc_ctl(20, "let vos=v(out)-v(ip)\nprint vos"), extra="XR1 vdd rx 0 rppd w=0.5e-6 l=5e-6\nRx rx 0 1k\n"),
      ini=INI_PDK + sp + o), mc=True, minimum=20)


def own(ng, ngl, net):
    B = "6 Own netlists"
    print(f"\n== {B}  ({ngl})\n   {net}")
    t = net.read_text(errors="replace")
    mc = bool(re.search(r"(?im)^\s*setseed\b", t) and re.search(r"(?im)^\s*(dowhile|repeat)\b", t))
    compare_net(B, net.name, ng, ngl, net, OUT / "cache", mc=mc)


# ------------------------------------------------------------------------------------------------------ main
def search(extra):
    wanted = {"sky130.lib.spice", "sm141064.spice", "sm141064.ngspice", "cornerMOSlv.lib", "psp103.osdi", "ngspice"}
    h, seen, found = {k: [] for k in wanted}, set(), set()
    for r in extra + ROOTS:
        if not r:
            continue
        r = Path(os.path.expanduser(r))
        if not r.is_dir() or r.resolve() in seen:
            continue
        seen.add(r.resolve())
        walked = set()
        for d, subs, fs in os.walk(r, followlinks=True):      # volare and ciel install PDKs as symbolic links
            real = os.path.realpath(d)
            if real in walked:                                # do not loop through links, or walk a folder twice
                subs[:] = []
                continue
            walked.add(real)
            subs[:] = [s for s in subs if s not in (".git", "node_modules", "sky130B", "xyce", "pdktrim_tests")]
            for f in wanted.intersection(fs):
                p = Path(d) / f                               # keep the path as found: it names the PDK layout
                if (f != "ngspice" or (os.access(p, os.X_OK) and p.is_file())) and p.resolve() not in found:
                    found.add(p.resolve())
                    h["sm141064.spice" if f == "sm141064.ngspice" else f].append(p)   # one list, in search order
    return h


def main():
    global PDKTRIM
    a = argparse.ArgumentParser(description="PDKtrim test suite")
    a.add_argument("--ngspice", action="append", default=[], help="ngspice to test (repeatable)")
    a.add_argument("--sky130", action="append", default=[], help="sky130.lib.spice (combined)")
    a.add_argument("--gf180", help="sm141064.spice or sm141064.ngspice")
    a.add_argument("--ihp", help="cornerMOSlv.lib")
    a.add_argument("--osdi", help="folder with psp103.osdi")
    a.add_argument("--binned", help="sky130.lib.spice from libs.tech/ngspice")
    a.add_argument("--with-binned", action="store_true", help="include SKY130 binned (slow)")
    a.add_argument("--root", action="append", default=[], help="extra folder to search")
    a.add_argument("--netlist", action="append", default=[], help="own netlist to compare (repeatable)")
    a.add_argument("--synthetic-only", action="store_true", help="only the synthetic PDK and your netlists")
    a.add_argument("--detect", action="store_true", help="only show what was found")
    a.add_argument("--pdktrim", help="pdktrim.py to test")
    a = a.parse_args()
    PDKTRIM = next((Path(p).expanduser().resolve() for p in (a.pdktrim, HERE / "pdktrim.py",
                    Path.home() / ".local/share/pdktrim/pdktrim.py") if p and Path(p).expanduser().exists()), None)
    if not PDKTRIM:
        sys.exit("pdktrim.py not found: install PDKtrim or use --pdktrim PATH.")
    pv = subprocess.run([sys.executable, str(PDKTRIM), "--version"], capture_output=True, text=True).stdout.strip()
    h = search(a.root) if not a.synthetic_only else {"ngspice": [], "sky130.lib.spice": [], "sm141064.spice": [], "sm141064.ngspice": [],
                                                     "cornerMOSlv.lib": [], "psp103.osdi": []}
    cand = a.ngspice or [shutil.which("ngspice") or ""] + [str(x) for x in h["ngspice"]]
    ngs, seen = [], set()
    for c in cand:
        c = shutil.which(os.path.expanduser(c)) if c else None
        if not c or Path(c).resolve() in seen:
            continue
        seen.add(Path(c).resolve())
        v = version(c)
        if num_version(v) >= 41:
            ngs.append((c, f"ngspice-{v} ({'/'.join(Path(c).resolve().parts[-3:-1])})"))
    if not ngs:
        sys.exit("No ngspice 41 or later found; use --ngspice PATH.")
    sky = [Path(x).expanduser().resolve() for x in a.sky130] or sorted(
        {p for p in h["sky130.lib.spice"] if p.parent.name in ("combined", "combined_models") and "vacask" not in str(p)})
    binn = (Path(a.binned).expanduser().resolve() if a.binned else
            next((p for p in h["sky130.lib.spice"] if str(p.parent).endswith("libs.tech/ngspice")), None)) \
        if (a.with_binned or a.binned) else None
    gf = Path(a.gf180).expanduser().resolve() if a.gf180 else next(
        (p for p in h["sm141064.spice"] if (p.parent / ("design" + p.suffix)).exists()), None)
    ih = Path(a.ihp).expanduser().resolve() if a.ihp else next(
        (p for p in h["cornerMOSlv.lib"] if (p.parent / "cornerHBT.lib").exists()), None)
    osdi = Path(a.osdi).expanduser().resolve() if a.osdi else (h["psp103.osdi"][0].parent if h["psp103.osdi"] else None)
    if a.synthetic_only:
        sky, binn, gf, ih = [], None, None, None

    print(f"PDKtrim under test: {PDKTRIM} ({pv})")
    for c, l in ngs:
        print(f"ngspice:           {l}  {c}")
    print(f"SKY130 combined:   {', '.join(map(str, sky)) or 'not found'}")
    print(f"SKY130 binned:     {binn or ('not found' if a.with_binned else 'not requested (--with-binned)')}")
    print(f"GF180:             {gf or 'not found'}\nIHP:               {ih or 'not found'}")
    print(f"IHP OSDI:          {osdi or 'not found (IHP MOS and resistors are skipped)'}")
    for n in a.netlist:
        print(f"Own netlist:       {Path(n).expanduser().resolve()}")
    if a.detect:
        return
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    t0 = time.perf_counter()
    for ng, ngl in ngs:
        synthetic(ng, ngl)
        for i, s in enumerate(sky):
            sky130(ng, ngl, s, f"SKY130 combined{f' {i + 1}' if len(sky) > 1 else ''}")
        if binn:
            sky130(ng, ngl, binn, "SKY130 binned", binned=True)
        if gf:
            gf180(ng, ngl, gf)
        if ih:
            ihp(ng, ngl, ih, osdi)
        for n in a.netlist:
            own(ng, ngl, Path(n).expanduser().resolve())

    count = Counter(r[3] for r in R)
    md = [f"# PDKtrim tests\n\n- {pv}: `{PDKTRIM}`\n- Date: {time.strftime('%Y-%m-%d %H:%M')}",
          f"- Duration: {time.perf_counter() - t0:.0f} s"] + [f"- {l}: `{c}`" for c, l in ngs]
    md += [f"- SKY130: `{s}`" for s in sky] + [f"- {k}: `{v}`" for k, v in (("SKY130 binned", binn), ("GF180", gf),
                                                                          ("IHP", ih), ("OSDI", osdi)) if v]
    md += ["", "Summary: " + ", ".join(f"{v} {k}" for k, v in count.most_common()), "",
           "| Block | Test | ngspice | State | Detail |", "|---|---|---|---|---|"]
    md += [f"| {b} | {p} | {n} | {e} | {d.replace('|', '/')} |" for b, p, n, e, d in R]
    (OUT / "results.md").write_text("\n".join(md) + "\n")
    print("\nSummary: " + ", ".join(f"{v} {k}" for k, v in count.most_common()))
    for b, p, n, e, d in R:
        if e in ("FAIL", "INVALID"):
            print(f"  {e}: {b} / {p} / {n}: {d}")
    print(f"Report: {OUT / 'results.md'}")
    sys.exit(1 if count["FAIL"] else 0)


if __name__ == "__main__":
    main()
