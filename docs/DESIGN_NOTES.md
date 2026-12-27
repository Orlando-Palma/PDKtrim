# PDKtrim design notes

How PDKtrim came to be, what was measured, what was decided and why. Written from the project log
(21–27 Dec 2026). "Test machine" means the development container (2 cores, Xeon 2.1 GHz); "author's PC" means
Windows with WSL2 Ubuntu 24.04. Times are wall-clock seconds of a complete `ngspice -b` run.

## 1. The problem

Every ngspice start reads the PDK model library, and so does every `reset` inside a Monte Carlo loop. For small
circuits that load is most of the simulation time.

First measurement (test machine, ngspice-47, one nFET `.op`, `.spiceinit` with `ngbehavior=hsa`,
`ng_nomodcheck`, `skywaterpdk`):

| PDK and library | Time per run |
|---|---|
| SKY130 `sky130_fd_pr` @29b5515, `combined_models/sky130.lib.spice tt` | 4.14 s |
| SKY130, library with only the two 1.8 V FETs | 0.042 s (same drain current, bit for bit) |
| GF180MCU, `design.spice` + `sm141064.spice typical` | 0.033 s |
| IHP SG13G2, `cornerMOSlv.lib mos_tt` | 0.086 s |
| IHP SG13G2, MOS lv + hv + HBT + RES + CAP + diodes | 0.124 s |

## 2. Prior art (search of 21 Dec 2026)

The problem is known: in 2022 Harald Pretl pointed out that SKY130's binned models make files huge and start-up
slow ([google/skywater-pdk #380](https://github.com/google/skywater-pdk/issues/380)).

| What | What it does | What it does not do |
|---|---|---|
| SKY130 combined/continuous models | Fewer `.model` cards than binned | Still loads every device |
| `spice_model_red.py` (open_pdks runtime) | Extracts one corner and flattens includes | Ignores the netlist; keeps every device of the section. Fails with the current combined library (`IndexError`) |
| ngspice 41–42 (`skywaterpdk`, `ng_nomodcheck`) | Faster parsing of large PDKs | Still reads the whole library |
| ngspice: removal of unused binned models | Saves memory after expansion | Only after reading everything |
| IHP SG13G2 | Libraries split by device family | Manual choice, per family |
| ngspice `.libsave` (since 41) | Saves an expanded section | Copies the rest of the netlist too; must run on a netlist with only that line |
| LOADBench (arXiv 2610.21591) | Publishes a SKY130 combined reduced to the MOSFETs it uses | No tool to generate it |
| SPRack (MIT, 2026) | Translates libraries between simulators, follows one section | Does not trim by device |
| Spectre, HSPICE, SIMetrix | `.lib` sections per corner | None found that trims by device from the netlist |

No open tool was found that reads the actual netlist, collects the instantiated models with everything they need and
writes a self-contained library. The name PDKtrim had no matches on PyPI or in a web search on 22 Dec 2026.

## 3. Root cause of the slow start in SKY130

- `sky130.lib.spice` (combined) has 49 sections with 635 `.include` lines; section `tt` uses 13.
- In ngspice-47, `read_a_lib()` (`src/frontend/inpcom.c`) reads the whole file with all its includes and only then
  looks for the section.
- Commit `3d4bf79` (6 Nov 2026, branch `pre-master-48`) expands includes only inside the requested section. With
  ngspice-48, much of the SKY130 combined gain disappears; the binned library still gains a lot (section 7).

Test machine, `.op` with one nFET and one pFET (IHP: one HBT), median of 3–10 runs:

| PDK | 47 full | 47 one corner, all devices | 47 trimmed | 48-dev full | 48-dev trimmed |
|---|---|---|---|---|---|
| SKY130 combined | 2.95 | 0.106 | 0.019 | 0.151 | 0.016 |
| SKY130 binned (`sky130_fd_pr/models`) | 11.3 | 1.87 | 0.031 | 2.50 | 0.032 |
| GF180MCU, MOS `typical` | 0.033 | 0.012 | 0.011 | 0.156 | 0.008 |
| GF180MCU, all families | 0.028 | 0.015 | 0.009 | 0.356 | 0.007 |
| IHP SG13G2, all families | 0.098 | 0.015 | 0.005 | 0.020 | 0.004 |

ICSPROUT 55 nm ships encrypted models (`.prot`, HSPICE only): ngspice cannot read them and no text trimmer can.

## 4. Monte Carlo: identical samples

The first prototype changed the Monte Carlo samples. Cause: ngspice turns every `.param` that contains `agauss`
into a function and draws a new number at every use, so removing unused parameters changes the random sequence.

Fix: also keep the top-level `.param` lines that draw random numbers, and those that use them directly. In SKY130
that is 54 more lines (287 kB against 285 kB). Verified: 500 samples identical in every printed digit (`tt_mm`,
ngspice-47 and 48-dev), and 20 to 100 in `mc`, `ss`, binned, GF180 `statistical` and IHP `hbt_typ_stat`.

Seed: `setseed 7` and `reset` once, before the loop. `.option seed=7` is applied again at every `reset` and repeats
the same sample.

Every `reset` processes the whole loaded library again, so trimming also saves per iteration. SKY130 combined
`tt_mm`, 500 iterations in one process (one run each):

| Circuit | 47 full | 47 one corner | 47 trimmed | 48-dev full | 48-dev trimmed |
|---|---|---|---|---|---|
| 2 FETs, `op` | 8.55 | 4.44 | 2.19 | 4.54 | 2.24 |
| OTA, `op` | 15.84 | 11.18 | 8.84 | 11.89 | 8.63 |
| OTA, `op` + `ac` | 24.42 | 19.44 | 16.71 | 20.12 | 17.87 |

## 5. Benchmark on the author's PC

`benchmark/benchmark_pdktrim.py` (then called `practica_pdk.py`). Seconds, full / trimmed. A: one `.op`;
B: `op`+`dc`+`ac`+`tran`; C: Monte Carlo of 200 samples in one process; D: 20 separate processes.
Results identical in every test, 200 distinct samples in every Monte Carlo, and a seed-8 control run detected.

Current SKY130 combined (`sky130_fd_pr`, clone of 22 Dec 2026), ngspice-47 against 48-dev:

| PDK, ngspice | A | B | C (200) | D (20) |
|---|---|---|---|---|
| SKY130, 47 | 2.324 / 0.021 | 2.703 / 0.088 | 5.239 / 1.172 | 54.230 / 0.432 |
| SKY130, 48-dev | 0.115 / 0.018 | 0.175 / 0.095 | 1.934 / 1.241 | 2.309 / 0.329 |
| GF180, 47 | 0.027 / 0.010 | 0.107 / 0.097 | 0.797 / 0.726 | 0.529 / 0.207 |
| GF180, 48-dev | 0.298 / 0.009 | 0.364 / 0.087 | 1.152 / 0.876 | 6.165 / 0.189 |
| IHP HBT, 47 | 0.083 / 0.007 | 0.110 / 0.036 | 0.392 / 0.143 | 1.617 / 0.128 |
| IHP HBT, 48-dev | 0.016 / 0.006 | 0.043 / 0.031 | 0.333 / 0.137 | 0.357 / 0.103 |
| IHP MOS, 47 | 0.085 / 0.015 | 0.207 / 0.130 | 1.592 / 1.384 | 1.776 / 0.300 |
| IHP MOS, 48-dev | 0.024 / 0.014 | 0.122 / 0.116 | 1.568 / 1.359 | 0.465 / 0.272 |

- SKY130 with 48-dev: the gain of one `.op` drops from 112 to 6.5 times; in separate processes from 125 to 7 times.
- GF180 with 48-dev loads about 11 times slower than with 47 (0.298 s against 0.027 s); trimming compensates it.
- The run of 21 Dec 2026 was the first test of the IHP MOS devices (PSP103 through OSDI), and they matched.

Cost of trimming (A, one `.op`; includes starting Python):

| Case | Full | Trimmed | Trim, no cache | Trim, with cache | Net per run with cache |
|---|---|---|---|---|---|
| SKY130 volare `bdc9412b`, 47 | 0.922 | 0.033 | 1.180 | 0.106 | +0.78 |
| SKY130 current, 47 | 2.831 | 0.023 | 2.882 | 0.102 | +2.71 |
| SKY130 current, 48-dev | 0.111 | 0.020 | 0.400 | 0.141 | −0.05 |
| GF180, 47 | 0.027 | 0.011 | 0.242 | 0.057 | −0.04 |
| GF180, 48-dev | 0.302 | 0.009 | 0.401 | 0.047 | +0.25 |
| IHP MOS, 47 | 0.100 | 0.017 | 0.200 | 0.055 | +0.03 |
| IHP MOS, 48-dev | 0.026 | 0.014 | 0.131 | 0.053 | −0.04 |

Unexplained variation: the full load of the author's SKY130 with 47 measured 2.987 s on 21 Dec and 0.922 s on
22 Dec, same file and same ngspice. Comparisons within one run are valid; absolute times across sessions are not.

## 6. Problems found in the PDKs and in ngspice

- **Old SKY130 with ngspice-48:** volare `bdc9412b` (Jan 2024) has lines such as `.param x = {a} + b*AGAUSS(...)`,
  with part of the expression outside the braces. ngspice-47 accepted them; 48-dev (commit `940bb50`, 16 Oct 2026)
  rejects them with "; sign expected". The full library fails too, so the tests report INVALID, not FAIL.
- **Process Monte Carlo with the old SKY130:** the spread comes out much smaller. nFET 1.8 V, W/L = 1/0.5,
  1000 samples, ngspice-47, σ/mean of the current in section `mc`: 1.17 % (`e4bf90b`) against 9.17 % (`29b5515`).
  In `tt_mm` they agree (7.34 % and 7.43 %). Fixed upstream in `sky130_fd_pr` commit `46106d6` (26 Oct 2026).
- **GF180 with ngspice-48-dev** opens `sm141064.spice` 8 times instead of once (5–13 times slower). Worth reporting
  to ngspice.
- **ngspice-42 cannot load the IHP OSDI files**, even with the full library.
- **ngspice pre-master-48 after 23 Dec 2026 truncates `print` output to 7 characters** (`-7.16214e-05` prints as
  `-7.1621`): commit `5314f23` calls `snprintf(buf, sizeof(buf), ...)` with `buf` a pointer. Found on 27 Dec 2026 at
  commit `3dd4f74` and reported upstream. PDKtrim still sees full and trimmed runs as identical (both are cut the same
  way), but the printed values are wrong; use ngspice-47 or a build before `5314f23` until it is fixed.

## 7. xschem integration

Decisions, in order:

1. **A menu in xschem** (21 Dec), because the author wanted the trimmer inside the manual design flow, not only
   in scripts.
2. **Its own namespace, menu and xschemrc block,** so it coexists with other xschem add-ons and PDK menus:
   separate Tcl namespace, menu, BEGIN/END markers, cache folder, environment variable prefix and file marker
   (`.pdktrim.`). The menu is added with `append` to `user_startup_commands`, after the PDK's xschemrc, so the PDK's
   own menu is kept. The trimmed library is always loaded with `.lib <file> <section>`, never `.include`, so tools
   that filter model lines by `.lib` still recognise it.
3. **No PDK files are replaced.** PDKtrim simulates a copy of the netlist (`<cell>.pdktrim.spice`) that loads
   `<cell>.pdktrim.<library>`. The netlist on disk, LVS and DRC never see it.
4. **Substitution instead of a separate Simulate button** (23 Dec, decided by the author). The flow is: optionally
   trim, tick which tools use the trimmed PDK, and simulate as usual. Simulate is intercepted with Tcl execution
   traces (`enter`/`leave`) on `::simulate` that change the ngspice command only during that call; xschem's
   simulation settings are never written. In the terminal, only `pdktrim-ngspice` is substituted.
5. **Every simulation trims again** from the netlist of that moment, from a cache of the expanded PDK section
   (`~/.cache/pdktrim`, keyed by library, section, ngspice and `.spiceinit`, invalidated by size and mtime of every
   included file). With cache it costs 0.05–0.14 s.
6. **Fall back, never block.** If trimming is not safe (no `.lib` line, an included file with its own `.lib`, a
   device without definition, a netlist already trimmed, any error) the netlist is simulated as it is.
7. **Estimate savings** runs only 4 simulations (full, trimmed, full, trimmed). At the author's suggestion the cost
   per simulation comes from the second run and the extra of the first (cold files) is added once, like the trim.

Bugs found while using it on the author's PC, all fixed:

- Trimming the first time froze xschem (reading the binned library without cache): it now runs in the background.
- An "undriven node" ERC window appeared: PDKtrim no longer writes the netlist with `-erc`, as xschem's Simulate.
- xschem 3.4.4's default simulator is `$terminal -e 'ngspice -i "$N" -a || sh'`; the substitution did not recognise
  the single quote, so it never substituted. Without `xterm` that simulator runs nothing: the manual now says to
  choose "Ngspice batch".
- With "Ngspice batch", xschem showed "Failed" although the simulation ended well: Tcl treats any stderr text as an
  error, and PDKtrim's notice went there. Under xschem (`PDKTRIM_XSCHEM=1`) the notice now goes to stdout.

## 8. Validation

Criterion for every test: the full and the trimmed library give the same printed values in every digit and the
same data files byte for byte, except the date. For Monte Carlo the samples must also vary.

- **Test suite** (`src/test_pdktrim.py`): 12 tests on a synthetic PDK (bins, mismatch MC, user `.param` overriding
  or using PDK ones, nested hierarchy, two `.lib` sections, post-layout include, five analyses with `.raw`, another
  corner, `sourcepath`, upper-case `.LIB`), 11 on fallback, cache and wrapper, and the real PDKs: SKY130 (FETs
  01v8/lvt/hvt/5V, resistor, pnp, diode, MIM, OTA, mismatch and process MC, `ss` at 85 °C), binned, GF180 and IHP
  (HBT, MIM, diode, MC; MOS and `rppd` through OSDI).
- **Author's PC, version 1.0.1 (27 Dec 2026):** 97 PASS, 0 FAIL, 1 INVALID with ngspice 42 and 47, three SKY130
  combined, SKY130 binned, GF180 and IHP with OSDI. The INVALID is IHP MOS with ngspice-42 (section 6).
- **Author's own designs (22 Dec 2026, ngspice-47):** five netlists identical, two post-layout. An OTA
  testbench went from 4.14 s to 0.03 s; a post-layout testbench with a long transient went from 229 s to 210 s
  (with parasitics the load weighs little).
- **Clean install on the test machine (27 Dec 2026):** empty HOME, PDKs under `$PDK_ROOT` with the standard
  layout, three projects installed following only the manual. Trim, substitution, simulation and the demo graphs
  worked in SKY130 and GF180; IHP trims (its library is found through `sourcepath`) but could not simulate there for
  lack of OSDI. `pdktrim-ngspice` gave identical results; uninstalling restored the xschemrc. Test suite with
  ngspice 47 and 48-dev: 66 PASS, 0 FAIL, 6 INVALID (old SKY130 with 48), 2 SKIPPED (no OSDI). SKY130 binned with
  48-dev still went from 1.54 s to 0.03 s per run (47: 8.83 s to 0.03 s).
- **Python 3.8:** compiles and the 23 synthetic tests pass.

## 9. Open items

- Choose a license before making the repository public.
- Not tested on the author's PC: the IHP demo inside IHP's own xschem environment, and the default terminal
  simulator with `xterm`.
- Possible improvement: keep only the bins a design uses (by L and W/nf). In the demo the trimmed binned file still
  holds 48 bins per FET subcircuit. Not done because the trimmed load already costs little and a sweep that changes
  geometry could fall into a removed bin.
