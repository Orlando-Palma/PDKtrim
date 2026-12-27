#!/usr/bin/env python3
"""PDKtrim - a PDK model library trimmed to the devices an ngspice netlist uses.

Writes <netlist>.pdktrim.spice and <netlist>.pdktrim.<library> next to the netlist; the original is not touched.
It keeps what is used, its dependencies and the .param lines that draw random numbers (agauss...), so the nominal
point is identical and a Monte Carlo run with the same seed gives the same samples. If something cannot be trimmed
safely, it does not trim.

    pdktrim.py NETLIST                      trim
    pdktrim.py NETLIST --review             trim, describe what was kept and show the trimmed netlist
    pdktrim.py NETLIST --compare [--estimate 1000]
                                            2 full and 2 trimmed runs; estimate the time saved
    pdktrim.py --run -- ngspice ARGS        run ngspice with the trimmed netlist (substitution)
    pdktrim.py --cache-list                 what is in the cache
    pdktrim.py --version

Monte Carlo: set the seed once in .control, before the loop (setseed 7, then reset).
Requires ngspice 41 or later (.libsave). Does not work with encrypted models.
"""
import argparse, hashlib, json, os, re, shutil, statistics, subprocess, sys, tempfile, time
from collections import Counter
from pathlib import Path

VERSION = "1.0.1"
RANDOM = re.compile(r"\b(a?gauss|a?unif|limit)\s*\(")
NAME = re.compile(r"[a-z_]\w*(?:\.\d+)?")
NO_BIN = re.compile(r"\.\d+$")


class Failure(Exception):
    pass


def read(p):
    return Path(p).read_text(encoding="utf-8", errors="replace")


def lines(text):
    """Joins continuation lines (+) and drops full-line comments."""
    out = []
    for l in text.splitlines():
        s = l.lstrip()
        if s.startswith("+") and out:
            out[-1] += " " + s[1:]
        elif s and not s.startswith("*"):
            out.append(l)
    return out


def names(text):
    return {NO_BIN.sub("", t) for t in NAME.findall(text.lower())}


def blocks(text):
    """List of (kind, names it defines, lines), in the original order."""
    L, out, i = lines(text), [], 0
    while i < len(L):
        l = L[i].strip().lower()
        if l.startswith(".subckt"):
            j, depth = i, 0
            while j < len(L):
                q = L[j].strip().lower()
                depth += q.startswith(".subckt")
                depth -= q.startswith(".ends")
                j += 1
                if depth == 0:
                    break
            out.append(("subckt", [l.split()[1]], L[i:j]))
            i = j
            continue
        if l.startswith(".model"):
            out.append(("model", [NO_BIN.sub("", l.split()[1])], [L[i]]))
        elif l.startswith(".param"):
            out.append(("param", re.findall(r"([a-z_]\w*)\s*=(?!=)", l), [L[i]]))
        elif l.startswith(".func"):
            out.append(("func", re.findall(r"\.func\s+(\w+)", l), [L[i]]))
        else:
            out.append(("other", [], [L[i]]))
        i += 1
    return out


def trim(text, used):
    bl = blocks(text)
    idx = {}
    for k, (_, ns, _l) in enumerate(bl):
        for n in ns:
            idx.setdefault(n, []).append(k)
    uses = [names("\n".join(b[2])) for b in bl]
    draws = {n for b in bl if b[0] == "param" and RANDOM.search(b[2][0].lower()) for n in b[1]}
    queue = [k for n in used for k in idx.get(n, [])]
    queue += [k for k, b in enumerate(bl) if b[0] == "other"]
    queue += [k for k, b in enumerate(bl)
              if b[0] == "param" and (RANDOM.search(b[2][0].lower()) or uses[k] & draws)]
    keep = set()
    while queue:
        k = queue.pop()
        if k not in keep:
            keep.add(k)
            queue += [q for x in uses[k] for q in idx.get(x, []) if q not in keep]
    count = {t: (sum(b[0] == t for b in bl), sum(bl[k][0] == t for k in keep))
             for t in ("subckt", "model", "param")}
    return "\n".join("\n".join(bl[k][2]) for k in sorted(keep)) + "\n", count, set(idx)


def spiceinit(base):
    for d in (base, Path.home()):
        if (d / ".spiceinit").exists():
            return d / ".spiceinit"
    return None


def locate(lib, base):
    """Actual path of the library: absolute, next to the netlist, or in the sourcepath of .spiceinit."""
    path = Path(os.path.expandvars(os.path.expanduser(lib)))
    if path.is_absolute():
        return path if path.exists() else None
    dirs, ini = [base], spiceinit(base)
    for l in (read(ini).splitlines() if ini else []):
        if "sourcepath" in l and not l.lstrip().startswith("*"):
            dirs += [Path(os.path.expandvars(d)) for d in re.findall(r"[^\s()=]+", l) if "/" in d]
    return next(((d / path).resolve() for d in dirs if (d / path).exists()), None)


def files_of(path, seen=None):
    """The library and everything it includes, to notice when the PDK changes."""
    seen = {} if seen is None else seen
    path = Path(os.path.normpath(path))
    if str(path) in seen or not path.is_file():
        return seen
    e = path.stat()
    seen[str(path)] = [e.st_size, e.st_mtime_ns]
    for m in re.finditer(r"(?im)^\s*\.(inc\w*|lib)[ \t]+[\"']?([^\"'\s]+)[\"']?([ \t]+\S+)?", read(path)):
        if m.group(1).lower() != "lib" or m.group(3):
            files_of(path.parent / m.group(2), seen)
    return seen


def valid(f_json):
    try:
        for p, (size, mt) in json.loads(read(f_json))["files"].items():
            e = os.stat(p)
            if (e.st_size, e.st_mtime_ns) != (size, mt):
                return False
        return True
    except (OSError, ValueError, KeyError):
        return False


def flatten(lib, section, base, ngspice, cache=None):
    """ngspice expands the section with .libsave, in a netlist that holds only that line."""
    path, ini = locate(lib, base), spiceinit(base)
    f_lib = f_json = None
    if cache and path:
        ng = Path(shutil.which(ngspice) or ngspice).resolve()
        e = ng.stat() if ng.exists() else None
        key = [str(path), section.lower(), str(ng), e and [e.st_size, e.st_mtime_ns], read(ini) if ini else ""]
        h = hashlib.sha1(json.dumps(key).encode()).hexdigest()[:16]
        cache = Path(cache).expanduser()
        cache.mkdir(parents=True, exist_ok=True)
        f_lib, f_json = cache / f"{h}.lib", cache / f"{h}.json"
        if f_lib.exists() and valid(f_json):
            return read(f_lib)
    with tempfile.TemporaryDirectory() as d:
        if ini:
            shutil.copy(ini, d)
        (Path(d) / "a.cir").write_text(f'* flatten\n.libsave "{path or lib}" {section}\n.end\n')
        r = subprocess.run([ngspice, "-b", "a.cir"], cwd=d, capture_output=True, text=True, errors="replace")
        done = sorted(Path(d).glob("lib_out*.lib"))
        if not done:
            txt = r.stderr or r.stdout
            hint = ("a file the library includes is missing; check that the PDK is complete"
                    if re.search(r"Could not find include|can't find|No such file", txt, re.I) else
                    "ngspice does not know .libsave: ngspice 41 or later is needed"
                    if re.search(r"libsave", txt, re.I) else "ngspice could not read the library")
            raise Failure(f"Could not read section {section} of {lib} with {ngspice} ({hint}):\n{txt[-600:]}")
        text = read(done[0])
    if f_lib:
        meta = {"source": str(path), "section": section, "ngspice": key[2], "kB": len(text) // 1000,
                "date": time.strftime("%Y-%m-%d %H:%M"), "files": files_of(path)}
        for f, t in ((f_lib, text), (f_json, json.dumps(meta))):
            tmp = f.with_name(f"{f.name}.{os.getpid()}")
            tmp.write_text(t)
            os.replace(tmp, f)
    return text


IS_LIB = re.compile(r"(?im)^\s*\.lib\s+(\"[^\"]+\"|'[^']+'|\S+)\s+[\"']?(\w+)[\"']?.*$")
MARK = ".pdktrim."
OLD_MARK = ".recortada."          # files from the earlier Spanish-named prototype


def included(text, base, seen, libs_inside):
    """Text of the netlist's .include files (to see which devices they use) and whether one loads its own .lib."""
    out = ""
    for m in re.finditer(r"(?im)^\s*\.inc(?:lude)?\s+[\"']?([^\"'\s]+)", text):
        p = Path(os.path.expandvars(os.path.expanduser(m.group(1))))
        p = p if p.is_absolute() else base / p
        if p in seen:
            continue
        seen.add(p)
        if p.exists():
            t = read(p)
            if IS_LIB.search(t):
                libs_inside.append(str(p))
            out += t + "\n" + included(t, p.parent, seen, libs_inside)
        else:
            print(f"Warning: {p} not found; if it uses PDK devices, they could be missing.")
    return out


def prepare(net, ngspice, cache):
    """Writes <netlist>.pdktrim.spice and the trimmed library. Raises Failure if trimming is not safe."""
    text, base = read(net), net.parent
    libs = [(m.group(1).strip("\"'"), m.group(2)) for m in IS_LIB.finditer(text)]
    if not libs:
        raise Failure("The netlist has no .lib <file> <section> lines; there is nothing to trim.")
    if any(MARK in f or OLD_MARK in f for f, _ in libs):
        raise Failure("This netlist already uses a trimmed library.")
    libs_inside = []
    body = "\n".join(lines(IS_LIB.sub("", text))) + "\n" + included(text, base, set(), libs_inside)
    if libs_inside:
        raise Failure("An included file loads its own library (.lib): " + ", ".join(libs_inside)
                      + ". Trimming only the netlist's library would leave duplicate models.")
    flat = "".join(flatten(f, s, base, ngspice, cache) for f, s in libs)
    short, count, defined = trim(flat, names(body))
    own = {l.split()[1].lower() for l in lines(body) if l.strip().lower().startswith(".subckt")}
    missing = set()
    for l in lines(body):
        if l.strip()[:1].lower() == "x":
            l = re.sub(r"\s[;$].*", "", re.sub(r"'[^']*'|\{[^}]*\}|\"[^\"]*\"", "0", l))
            fields = [c for c in re.sub(r"\s*=\s*", "=", l).split()[1:] if "=" not in c and c.lower() != "params:"]
            if fields and fields[-1].lower() not in defined | own:
                missing.add(fields[-1])
    if missing:
        raise Failure(f"Could not find the definition of {', '.join(sorted(missing))}; not trimmed.")
    sec = libs[0][1] if len(libs) == 1 else "pdktrim"
    f_lib = base / f"{net.stem}{MARK}{Path(libs[0][0]).name}"
    f_net = base / f"{net.stem}{MARK}spice"
    f_lib.write_text(f"* Generated by PDKtrim from: {'; '.join(f'{f} {s}' for f, s in libs)}\n"
                     f".lib {sec}\n{short}.endl {sec}\n")
    times = iter(range(len(libs)))
    f_net.write_text(IS_LIB.sub(
        lambda m: f'.lib "{f_lib}" {sec}' if next(times) == 0 else "* (included in the trimmed library by PDKtrim)",
        text))
    return dict(libs=libs, count=count, kb=(len(flat) // 1000, len(short) // 1000), f_lib=f_lib, f_net=f_net,
                short=short)


def report(r):
    for t, (x, y) in r["count"].items():
        print(f"{t:7s} {x:4d} -> {y}")
    print(f"size    {r['kb'][0]} kB -> {r['kb'][1]} kB\nmodels: {r['f_lib']}\nnetlist: {r['f_net']}")


def review(r):
    bl = blocks(r["short"])
    sub = sorted(b[1][0] for b in bl if b[0] == "subckt")
    mod = sorted({b[1][0] for b in bl if b[0] == "model"})
    print(f"PDKtrim {VERSION}: PDK trimmed for this netlist\n")
    for f, s in r["libs"]:
        print(f"Library: {f}  section {s}")
    print(f"\nKept {len(sub)} subcircuits, {len(mod)} .model families and "
          f"{sum(b[0] == 'param' for b in bl)} .param lines ({r['kb'][0]} kB -> {r['kb'][1]} kB).")
    if sub:
        print("\nSubcircuits:\n  " + "\n  ".join(sub))
    if mod:
        print("\n.model families:\n  " + "\n  ".join(mod))
    print("\nFrom the full library:")
    for t, (x, y) in r["count"].items():
        print(f"  {t:7s} {x:4d} -> {y}")
    print(f"\nFiles written:\n  models:  {r['f_lib']}\n  netlist: {r['f_net']}")
    print("\nTo simulate with them in your normal flow: PDKtrim > Substitute full PDK with trimmed in >"
          " xschem Simulate button (or the pdktrim-ngspice command in the terminal), then simulate as usual."
          " Each simulation trims again from the netlist of that moment, using the cache.")
    print("\n" + "=" * 70 + "\nTrimmed netlist (the copy ngspice simulates):\n" + "=" * 70)
    print(read(r["f_net"]).rstrip())


def list_cache(cache):
    fs = sorted(Path(cache).expanduser().glob("*.json")) if cache else []
    print(f"PDKtrim: cache in {cache}\n")
    if not fs:
        print("The cache is empty.")
    for f in fs:
        try:
            m = json.loads(read(f))
            ok = "valid" if valid(f) else "STALE (the PDK changed; it is rebuilt automatically)"
            print(f"{m['date']}  {m['kB']:5d} kB  section {m['section']:10s} {ok}\n    {m['source']}\n"
                  f"    ngspice: {m['ngspice']}")
        except (OSError, ValueError, KeyError):
            print(f"{f.name}: no readable data (from an older version; it is rebuilt automatically)")


def file_times(d):
    return {p: p.stat().st_mtime_ns for p in d.iterdir() if p.is_file()}


def run(netlist, ngspice, raw):
    """Time, printed values and data files the simulation wrote."""
    before = file_times(netlist.parent)
    cmd = [ngspice, "-b", netlist.name]
    if not re.search(r"(?im)^\s*\.control", read(netlist)):
        cmd[2:2] = ["-r", raw]
    t = time.perf_counter()
    r = subprocess.run(cmd, cwd=netlist.parent, capture_output=True, text=True, errors="replace",
                       stdin=subprocess.DEVNULL)
    dt = time.perf_counter() - t
    data = {}
    for p, mt in file_times(netlist.parent).items():
        if before.get(p) != mt and p.suffix not in (".spice", ".log"):
            b = p.read_bytes()
            data[p.name] = re.sub(rb"(?m)^Date:.*$", b"", b[:4000]) + b[4000:]
    return dt, re.findall(r"(?m)^\s*(\S+)\s*=\s*([-+]?\d[\d.]*(?:e[-+]?\d+)?)", r.stdout), data, r


LOOP = re.compile(r"(?im)^(\s*dowhile\s+\w+\s*<=?\s*)(\d+)(\s*)$|^(\s*repeat\s+)(\d+)(\s*)$")


def n_iter(text):
    m = LOOP.search(text)
    return int(m.group(2) or m.group(5)) if m else 0


def sec_str(x):
    return f"{x:.1f} s" if x < 120 else f"{x/60:.1f} min" if x < 7200 else f"{x/3600:.1f} h"


def compare(net, ngspice, cache, rep, est):
    """Runs the netlist twice full and twice trimmed, alternating, and extrapolates to `est` simulations."""
    print(f"PDKtrim {VERSION}: estimated time saved\n")
    t = time.perf_counter()
    r = prepare(net, ngspice, cache)
    t_trim = time.perf_counter() - t
    raw = f"{net.stem}.compare.raw"
    T, V, D = {"full": [], "trimmed": []}, {"full": [], "trimmed": []}, {"full": [], "trimmed": []}
    order = []
    for i in range(rep):
        for q, f in (("full", net), ("trimmed", r["f_net"])):
            print(f"  run {len(order) + 1} of {2 * rep}: {q} ...", flush=True)
            dt, v, d, res = run(f, ngspice, raw)
            T[q].append(dt); V[q].append(v); D[q].append(d)
            order.append((q, dt))
            if q == "full" and i == 0:
                r_full = res
    if not V["full"][0] and not D["full"][0]:
        raise Failure("The simulation printed no values and wrote no files; there is nothing to compare.\n"
                      + r_full.stderr[-600:])
    print("\nRuns, in the order they were made:")
    for k, (q, dt) in enumerate(order, 1):
        print(f"  {k}. {q:8s} {dt:8.3f} s")
    # the first run of each pays once for the PDK files being cold on disk; later runs are the repeated cost
    tc = statistics.mean(T["full"][1:]) if rep > 1 else T["full"][0]
    tr = statistics.mean(T["trimmed"][1:]) if rep > 1 else T["trimmed"][0]
    xc, xr = max(T["full"][0] - tc, 0), max(T["trimmed"][0] - tr, 0)
    print(f"\nCost per simulation (without the first run): full {tc:.3f} s, trimmed {tr:.3f} s "
          f"({tc / tr:.1f} times)")
    if rep > 1:
        print(f"Extra of the first run (files not yet in memory; paid once): full {xc:.3f} s, trimmed {xr:.3f} s")
    print(f"Trimming: {t_trim:.3f} s this time ({r['kb'][0]} kB -> {r['kb'][1]} kB). Done once; "
          "afterwards it comes from the cache.")
    text = read(net)
    n = n_iter(text)
    mc = n > 1 and re.search(r"(?im)^\s*setseed\b", text)
    repeatable = all(x == V["full"][0] for x in V["full"]) and all(x == D["full"][0] for x in D["full"])
    v1, v2, d1, d2 = V["full"][0], V["trimmed"][0], D["full"][0], D["trimmed"][0]
    dif = [i for i, (p, q) in enumerate(zip(v1, v2)) if p != q]
    bad = sorted(k for k in d1.keys() | d2.keys() if d1.get(k) != d2.get(k))
    identical = (len(v1) == len(v2) and not dif and not bad
                 and all(x == v1 for x in V["trimmed"]) and all(x == d1 for x in D["trimmed"]))
    if mc:
        var = Counter(k for k, _ in v1).most_common(1)[0][0] if v1 else "?"
        m = [x for k, x in v1 if k == var]
        print(f"\nMonte Carlo: loop of {n} iterations with a fixed seed; {len(m)} samples of {var}, "
              f"{len(set(m))} distinct.")
    elif n > 1:
        print(f"\nWARNING: there is a loop of {n} iterations but no 'setseed'; without a fixed seed each run "
              "draws different samples.")
    else:
        print("\nNote: the netlist has no Monte Carlo loop; the estimate holds for the simulation as it is.")
    if not repeatable:
        print("\nWARNING: the two full runs did not give the same results, so values cannot be compared. "
              "If it is a Monte Carlo run, fix the seed (setseed and reset before the loop).")
    elif identical:
        print(f"\nIDENTICAL: the {len(v1)} printed values match in every digit"
              + (f" and so do {len(d1)} data file(s): {', '.join(sorted(d1))}." if d1 else "."))
    else:
        print(f"\nDIFFERENT: {len(v1)} and {len(v2)} printed values, {len(dif)} do not match."
              + (f" First: {v1[dif[0]]} vs {v2[dif[0]]}." if dif else "")
              + (f" Different files: {', '.join(bad)}." if bad else ""))
        print("Use the full library for this circuit.")
    a = tc - tr
    print(f"\nEstimate for {est} simulations like this one:")
    print(f"  full                         {sec_str(est * tc + xc)}")
    print(f"  trimmed (with one trim)      {sec_str(est * tr + xr + t_trim)}")
    print(f"  saved                        {sec_str(est * a + xc - xr - t_trim)}" if est * a + xc > xr + t_trim else
          "  saved                        nothing: trimming does not pay off here")
    if n > 1:
        print(f"Each simulation draws {n} samples. Counting {est} samples instead of {est} simulations "
              f"(about {est / n:g} simulations): {sec_str(max(est / n * a + xc - xr - t_trim, 0))} saved.")
    print(f"\nThis is an approximation: {est} times the cost per simulation, plus the extra of the first run once"
          f" and the trim; it does not run the {est} simulations.")
    if repeatable and not identical:
        sys.exit(1)


def run_wrapper(args, ngspice, cache):
    """Substitution: runs ngspice with the trimmed netlist; if that is not possible, with the original."""
    # Under xschem the notice goes to stdout: Tcl reports any stderr text as a failed command.
    out = sys.stdout if os.environ.get("PDKTRIM_XSCHEM") else sys.stderr
    real = ngspice or "ngspice"
    args = list(args)
    if args and Path(args[0]).name.startswith("ngspice"):
        args = args[1:]
    idx = [i for i, x in enumerate(args) if not x.startswith("-") and Path(x).is_file()
           and (i == 0 or args[i - 1] not in ("-r", "-o", "--rawfile", "--output"))]
    if idx:
        net = Path(args[idx[-1]]).resolve()
        try:
            r = prepare(net, real, cache)
            args[idx[-1]] = str(r["f_net"])
            print(f"PDKtrim: simulating with trimmed models ({r['kb'][0]} kB -> {r['kb'][1]} kB): {r['f_net'].name}",
                  file=out, flush=True)
        except Failure as e:
            print(f"PDKtrim: not trimmed, simulating the netlist as is. {str(e).splitlines()[0]}",
                  file=out, flush=True)
        except Exception as e:            # never prevent the simulation
            print(f"PDKtrim: unexpected error ({e!r}); simulating the netlist as is.", file=out, flush=True)
    os.execvp(real, [real] + args)


def main():
    a = argparse.ArgumentParser(description="PDKtrim: trims the PDK models to the ones the netlist uses.")
    a.add_argument("netlist", nargs="?")
    a.add_argument("--ngspice", default=os.environ.get("PDKTRIM_NGSPICE", "ngspice"), help="ngspice executable")
    a.add_argument("--cache", default=os.environ.get("PDKTRIM_CACHE"), help="cache folder")
    a.add_argument("--review", action="store_true", help="describe what was kept and show the trimmed netlist")
    a.add_argument("--compare", action="store_true", help="time full against trimmed and estimate the saving")
    a.add_argument("--repeat", type=int, default=2, help="runs of each when comparing (2)")
    a.add_argument("--estimate", type=int, default=1000, help="estimate the saving for N simulations (1000)")
    a.add_argument("--cache-list", action="store_true", help="list the cache")
    a.add_argument("--version", action="version", version=f"PDKtrim {VERSION}")
    a.add_argument("--run", action="store_true", help="-- ngspice ARGS: run ngspice with the trimmed netlist")
    argv = sys.argv[1:]
    rest = None
    if "--run" in argv:                        # whatever follows goes to ngspice unchanged
        k = argv.index("--run")
        argv, rest = argv[:k + 1], argv[k + 1:]
        rest = rest[1:] if rest[:1] == ["--"] else rest
    a = a.parse_args(argv)
    if a.run:
        return run_wrapper(rest, a.ngspice, a.cache)
    if a.cache_list:
        return list_cache(a.cache)
    if not a.netlist:
        raise Failure("Missing netlist.")
    net = Path(a.netlist).resolve()
    if a.compare:
        return compare(net, a.ngspice, a.cache, max(1, a.repeat), a.estimate)
    r = prepare(net, a.ngspice, a.cache)
    review(r) if a.review else report(r)


if __name__ == "__main__":
    try:
        main()
    except Failure as e:
        sys.exit(str(e))
