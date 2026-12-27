#!/usr/bin/env python3
"""benchmark_pdktrim.py - times the full PDK library against the PDKtrim library on SKY130, GF180MCU and IHP SG13G2.

The test suite (test_pdktrim.py) checks that results are identical; this script measures how much time trimming
saves and when it pays for itself. It is the source of the timing tables in the documentation.

Uses PDKtrim: pdktrim.py in this folder or the one the xschem menu installed. It does not modify the PDKs:
everything it writes goes to benchmark_results/ in the current folder.

    python3 benchmark_pdktrim.py --detect      only show what it found
    python3 benchmark_pdktrim.py --quick       short run (10 samples, 1 repetition)
    python3 benchmark_pdktrim.py               full benchmark (5 to 10 minutes)

If something is not found: --ngspice PATH --sky130 PATH --gf180 PATH --ihp PATH --osdi FOLDER --root FOLDER
  (--sky130: sky130.lib.spice combined; --gf180: sm141064.spice or .ngspice; --ihp: cornerMOSlv.lib)

Tests, for each PDK (5-transistor OTA as a follower; for IHP also an HBT amplifier):
  A. one .op                       almost only the cost of loading the library
  B. op + dc + ac + tran           what happens to the gain when analyses are added
  C. Monte Carlo in one process    one load and N resets; each reset processes the loaded library again
  D. separate processes            sweeps from a script: every process pays the load
"""
import argparse, csv, os, platform, re, shutil, statistics as st, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOTS = [os.environ.get("PDK_ROOT"), "~/.volare", "~/.ciel", "~/mtpdk", "/home/claude/mtpdk",
         "/usr/local/share/pdk", "/usr/share/pdk"]
WANTED = {"sky130.lib.spice", "sm141064.spice", "sm141064.ngspice", "cornerMOSlv.lib", "psp103.osdi", "ngspice"}
VALUE = re.compile(r"(?m)^\s*(\S+)\s*=\s*([-+]?\d[\d.]*(?:e[-+]?\d+)?)")


def search(extra):
    found = {k: [] for k in WANTED}
    seen_roots, seen_files = set(), set()
    for r in extra + ROOTS:
        if not r:
            continue
        r = Path(os.path.expanduser(r))
        if not r.is_dir() or r.resolve() in seen_roots:
            continue
        seen_roots.add(r.resolve())
        walked = set()
        for d, subs, fs in os.walk(r, followlinks=True):      # volare and ciel install PDKs as symbolic links
            real = os.path.realpath(d)
            if real in walked:
                subs[:] = []
                continue
            walked.add(real)
            subs[:] = [s for s in subs if s not in (".git", "node_modules", "sky130B", "xyce", "benchmark_results")]
            for f in WANTED.intersection(fs):
                p = Path(d) / f
                if (f != "ngspice" or (os.access(p, os.X_OK) and p.is_file())) and p.resolve() not in seen_files:
                    seen_files.add(p.resolve())
                    found["sm141064.spice" if f == "sm141064.ngspice" else f].append(p)
    return found


def version(ng):
    try:
        t = subprocess.run([ng, "-v"], capture_output=True, text=True, errors="replace")
        m = re.search(r"ngspice-(\d+)", t.stdout + t.stderr)
        return int(m.group(1)) if m else 0
    except OSError:
        return 0


def ota(n, p, w, l, vdd, vcm, libs, ctl):
    return f"""* 5-transistor OTA as a follower
{libs}
Vdd vdd 0 {vdd}
Vip ip 0 dc {vcm} ac 1 pulse({vcm-0.02:.3f} {vcm+0.02:.3f} 1u 1n 1n 5u 10u)
Ib vdd nb 10u
xm0 nb nb 0 0 {n[0]} {w.format(4)} {l} {n[1]}
xm5 t nb 0 0 {n[0]} {w.format(8)} {l} {n[1]}
xm1 a ip t 0 {n[0]} {w.format(10)} {l} {n[1]}
xm2 out out t 0 {n[0]} {w.format(10)} {l} {n[1]}
xm3 a a vdd vdd {p[0]} {w.format(8)} {l} {p[1]}
xm4 out a vdd vdd {p[0]} {w.format(8)} {l} {p[1]}
Cl out 0 1p
.control
set numdgt=12
{ctl}
.endc
.end
"""


def hbt(libs, ctl):
    return f"""* HBT npn13G2 amplifier
{libs}
Vcc vdd 0 1.2
Vip ip 0 dc 0.85 ac 1 pulse(0.84 0.86 1u 1n 1n 5u 10u)
Rc vdd out 500
xq out ip 0 0 npn13G2 Nx=1
.control
set numdgt=12
{ctl}
.endc
.end
"""


def control(kind, n):
    if kind == "op":
        return "op\nprint v(out)"
    if kind == "several":
        return ("op\nprint v(out)\ndc vip 0.6 1.0 0.005\nmeas dc dc1 find v(out) at=0.8\n"
                "ac dec 20 1 1g\nmeas ac g1 find vdb(out) at=1meg\n"
                "tran 5n 20u\nmeas tran t1 find v(out) at=8u")
    return f"setseed 7\nreset\nlet k=0\ndowhile k<{n}\nop\nprint v(out)\nreset\nlet k=k+1\nend"


def payback(cost, saving):
    """Runs needed for the saving per run to pay the cost of trimming."""
    if saving <= 0:
        return "never"
    n = cost / saving
    return "<1" if n < 1 else f"{n:.0f}" if n < 10000 else f"{n:.1e}"


def run(ng, f):
    t = time.perf_counter()
    r = subprocess.run([ng, "-b", f.name], cwd=f.parent, capture_output=True, text=True, errors="replace",
                       stdin=subprocess.DEVNULL)
    return time.perf_counter() - t, VALUE.findall(r.stdout), r.stdout + r.stderr


def main():
    a = argparse.ArgumentParser(description="Times the full PDK library against the PDKtrim library.")
    for o in ("ngspice", "sky130", "gf180", "ihp", "osdi"):
        a.add_argument("--" + o)
    a.add_argument("--binned", help="sky130.lib.spice from libs.tech/ngspice")
    a.add_argument("--with-binned", action="store_true", help="add SKY130 binned (much slower)")
    a.add_argument("--root", action="append", default=[], help="extra folder to search")
    a.add_argument("--detect", action="store_true", help="only show what was found")
    a.add_argument("--quick", action="store_true", help="10 Monte Carlo samples, 1 repetition")
    a.add_argument("--samples", type=int, default=200, help="Monte Carlo samples in test C (200)")
    a.add_argument("--rep", type=int, default=5, help="timed repetitions (5; 3 at most for Monte Carlo)")
    a = a.parse_args()
    if a.quick:
        a.samples, a.rep = 10, 1
    trimmer = next((p for p in (HERE / "pdktrim.py", Path.home() / ".local/share/pdktrim/pdktrim.py")
                    if p.exists()), None)
    if not trimmer:
        sys.exit("pdktrim.py not found. Install PDKtrim first (install_pdktrim.py) or copy pdktrim.py to this folder.")

    h = search(a.root)
    cand = [str(x) for x in h["ngspice"]] + [shutil.which("ngspice") or ""]
    ng = a.ngspice or max((c for c in cand if c), key=version, default=None)
    ng = shutil.which(os.path.expanduser(ng)) if ng else None
    sky = [p for p in h["sky130.lib.spice"] if p.parent.name in ("combined", "combined_models")]
    binn = [p for p in h["sky130.lib.spice"] if str(p.parent).endswith("libs.tech/ngspice")]
    gf = [p for p in h["sm141064.spice"] if (p.parent / ("design" + p.suffix)).exists()]
    ihp = [p for p in h["cornerMOSlv.lib"] if (p.parent / "cornerHBT.lib").exists()]
    one = lambda opt, l: Path(opt).expanduser().resolve() if opt else (l[0] if l else None)
    R = {"SKY130 combined": one(a.sky130, sky),
         "SKY130 binned": one(a.binned, binn) if a.with_binned or a.binned else None,
         "GF180": one(a.gf180, gf), "IHP": one(a.ihp, ihp)}
    osdi = Path(a.osdi).expanduser().resolve() if a.osdi else (h["psp103.osdi"][0].parent if h["psp103.osdi"] else None)
    if osdi and not (osdi / "psp103.osdi").exists():
        osdi = None
    print(f"PDKtrim          {trimmer}")
    print(f"ngspice          {ng}  (version {version(ng) if ng else '-'})")
    for k, v in R.items():
        print(f"{k:16s} {v or ('not requested (--with-binned)' if 'binned' in k else 'NOT FOUND')}")
    print(f"{'IHP psp103.osdi':16s} {osdi or 'NOT FOUND (IHP MOS is skipped; the HBT still runs)'}")
    if a.detect:
        return
    if not ng or version(ng) < 41:
        sys.exit("ngspice 41 or later is needed; give its path with --ngspice.")

    out = Path.cwd() / "benchmark_results"
    out.mkdir(exist_ok=True)
    ini = "set ngbehavior=hsa\nset ng_nomodcheck\nset no_auto_braces\nset skywaterpdk\n"
    cases = []                      # (name, folder, function(kind, control_text) -> netlist)

    def add(name, extra, fn):
        d = out / re.sub(r"\W+", "_", name)
        d.mkdir(exist_ok=True)
        (d / ".spiceinit").write_text(ini + extra)
        cases.append((name, d, fn))

    for k in ("SKY130 combined", "SKY130 binned"):
        if R[k] and R[k].exists():
            add(k, "", lambda t, c, p=R[k]: ota(
                ("sky130_fd_pr__nfet_01v8", ""), ("sky130_fd_pr__pfet_01v8", ""), "w={}", "l=1", 1.8, 0.9,
                f'.lib "{p}" {"tt_mm" if t == "mc" else "tt"}', c))
    if R["GF180"] and R["GF180"].exists():
        g = R["GF180"].parent

        def fgf(t, c):
            s = "1" if t == "mc" else "0"
            d = re.sub(r"(?im)^(\.param\s+sw_stat_(?:global|mismatch)\s*=\s*)\d", r"\g<1>" + s,
                       (g / ("design" + R["GF180"].suffix)).read_text(errors="replace"))
            f = out / "GF180" / f"design_{t}.spice"
            f.write_text(d)
            sec = (["statistical", "bjt_statistical", "res_statistical", "mimcap_statistical"] if t == "mc" else
                   ["typical", "bjt_typical", "res_typical", "mimcap_typical"]) + ["diode_typical", "moscap_typical"]
            L = f'.include "{f}"\n' + "\n".join(f'.lib "{R["GF180"]}" {x}' for x in sec)
            return ota(("nfet_03v3", ""), ("pfet_03v3", ""), "w={}u", "l=1u", 3.3, 1.5, L, c)
        add("GF180", "", fgf)
    if R["IHP"] and R["IHP"].exists():
        m = R["IHP"].parent

        def lihp(t, mos):
            s = [("cornerHBT.lib", "hbt_typ_stat" if t == "mc" else "hbt_typ"),
                 ("cornerMOSlv.lib", "mos_tt_mismatch" if t == "mc" and mos else "mos_tt"), ("cornerMOShv.lib", "mos_tt"),
                 ("cornerRES.lib", "res_typ"), ("cornerCAP.lib", "cap_typ"), ("cornerDIO.lib", "dio_tt")]
            return "\n".join(f'.lib "{m / f}" {x}' for f, x in s)
        sp = f"setcs sourcepath = ( $sourcepath {m} )\n"
        add("IHP HBT", sp, lambda t, c: hbt(lihp(t, False), c))
        if osdi:
            sp += "".join(f"osdi '{osdi / x}'\n" for x in ("psp103.osdi", "psp103_nqs.osdi", "r3_cmc.osdi", "mosvar.osdi")
                          if (osdi / x).exists())
            add("IHP MOS", sp, lambda t, c: ota(
                ("sg13_lv_nmos", "ng=1 mm_ok=1" if t == "mc" else "ng=1"),
                ("sg13_lv_pmos", "ng=1 mm_ok=1" if t == "mc" else "ng=1"), "w={}u", "l=1u", 1.2, 0.8, lihp(t, True), c))
    if not cases:
        sys.exit("No PDK found. Use --root FOLDER or the path options.")

    rows, notes = [], []
    N, M = a.samples, (3 if a.quick else 20)
    title = {"op": "A. one .op", "several": "B. op+dc+ac+tran", "mc": f"C. MC {N} in one process"}
    for name, d, fn in cases:
        print(f"\n== {name}", flush=True)
        t_op = {}
        for kind in ("op", "several", "mc"):
            f = d / f"{kind}.spice"
            f.write_text(fn(kind, control(kind, N)))
            # cost of trimming: without cache (first time, reads the whole library) and with cache (later times)
            rr = 1 if a.quick else 3
            cold, warm = [], []
            for i in range(rr):
                cache = tempfile.mkdtemp(prefix="pdktrim_cache_")
                for lst in (cold, warm):
                    t = time.perf_counter()
                    rec = subprocess.run([sys.executable, str(trimmer), f.name, "--ngspice", ng, "--cache", cache],
                                         cwd=d, capture_output=True, text=True, errors="replace")
                    lst.append(time.perf_counter() - t)
                shutil.rmtree(cache, ignore_errors=True)
            t_cold, t_warm = st.median(cold), st.median(warm)
            m_net = re.search(r"^netlist:\s*(.+)$", rec.stdout, re.M)
            c = Path(m_net.group(1).strip()) if m_net else d / f"{kind}.pdktrim.spice"
            if not c.is_absolute():
                c = d / c
            if rec.returncode or not c.exists():
                notes.append(f"{name}, {title[kind]}: could not trim: {(rec.stdout + rec.stderr)[-300:]}")
                print("  ERROR while trimming; see results.md")
                continue
            kb = re.search(r"size\s+(\d+) kB -> (\d+) kB", rec.stdout)
            rep = 1 if a.quick else (a.rep if kind != "mc" else min(a.rep, 3))
            T = {"full": [], "trimmed": []}
            V = {}
            for i in range(rep + 1):            # the first round warms the disk cache and is not counted
                for q, net in (("full", f), ("trimmed", c)):
                    dt, V[q], txt = run(ng, net)
                    if i:
                        T[q].append(dt)
            expected = {"op": 1, "several": 4, "mc": N}[kind]
            v = V["full"]
            if len(v) != expected:
                e = [x for x in txt.splitlines() if "rror" in x][:3]
                notes.append(f"{name}, {title[kind]}: printed {len(v)} values, expected {expected}. {e}")
            same = "YES" if v and v == V["trimmed"] else "NO"
            distinct = len({x for _, x in v}) if kind == "mc" else ""
            tc, tr = st.median(T["full"]), st.median(T["trimmed"])
            if kind == "op":
                t_op = (f, c, t_cold, t_warm)
            rows.append([name, title[kind], *(kb.groups() if kb else ("", "")), tc, tr, tc / tr, tc - tr,
                         t_cold, t_warm, payback(t_cold, tc - tr), payback(t_warm, tc - tr), same, distinct])
            print(f"  {title[kind]:28s} full {tc:8.3f} s  trimmed {tr:8.3f} s  {tc/tr:6.1f}x  identical: {same}"
                  + (f"  distinct samples: {distinct}" if distinct != "" else ""), flush=True)
            print(f"  {'':28s} trim {t_cold:6.3f} s without cache, {t_warm:6.3f} s with cache;"
                  f" pays off in {payback(t_cold, tc - tr)} / {payback(t_warm, tc - tr)} runs", flush=True)
            if kind == "mc":                    # control: another seed must give other samples
                x = d / "mc_control.spice"
                x.write_text(c.read_text().replace("setseed 7", "setseed 8"))
                ok = "YES" if run(ng, x)[1] != v else "NO"
                notes.append(f"{name}: control with seed 8, the comparison detects the difference: {ok}")
        if t_op:
            s, vals = [], []
            for net in t_op[:2]:
                t = time.perf_counter()
                vals.append([run(ng, net)[1] for _ in range(M)])
                s.append(time.perf_counter() - t)
            same = "YES" if vals[0] == vals[1] and vals[0][0] else "NO"
            p = (s[0] - s[1]) / M                # saving per process; the trim is done once
            rows.append([name, f"D. {M} separate processes", "", "", s[0], s[1], s[0] / s[1], s[0] - s[1],
                         t_op[2], t_op[3], payback(t_op[2], p), payback(t_op[3], p), same, ""])
            print(f"  {'D. %d separate processes' % M:28s} full {s[0]:8.3f} s  trimmed {s[1]:8.3f} s  "
                  f"{s[0]/s[1]:6.1f}x  identical: {same}")
            print(f"  {'':28s} the trim pays off in {payback(t_op[2], p)} / {payback(t_op[3], p)} processes"
                  " (without / with cache)", flush=True)

    head = ["PDK", "Test", "kB full", "kB trimmed", "s full", "s trimmed", "speed-up", "saved s",
            "s trim without cache", "s trim with cache", "runs to pay off without cache",
            "runs to pay off with cache", "identical results", "distinct samples"]
    fmt = [[f"{x:.3f}" if isinstance(x, float) else str(x) for x in r] for r in rows]
    with open(out / "results.csv", "w", newline="") as o:
        csv.writer(o).writerows([head] + fmt)
    cpu = platform.processor()
    try:
        cpu = next((l.split(":")[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), cpu)
    except OSError:
        pass
    md = [f"# PDKtrim benchmark results\n\n- ngspice {version(ng)}: `{ng}`\n- CPU: {cpu}\n- System: {platform.platform()}",
          f"- Monte Carlo samples: {N}; repetitions: {a.rep} (MC: {1 if a.quick else min(a.rep, 3)});"
          " times in seconds, median",
          f"- PDKtrim: `{trimmer}`; its time includes starting Python. Without cache: first time with that library"
          " and corner. With cache: later times. 'Runs to pay off': how many simulations it takes for the saving to"
          " pay for the trim (in D, processes)."]
    md += [f"- {k}: `{v}`" for k, v in R.items() if v] + [f"- IHP OSDI: `{osdi}`", ""]
    md += ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(r) + " |" for r in fmt]
    md += ["", "## Notes"] + [f"- {n}" for n in notes]
    (out / "results.md").write_text("\n".join(md) + "\n")
    print(f"\nDone. Results in {out / 'results.md'}")


if __name__ == "__main__":
    main()
