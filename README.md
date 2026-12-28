# PDKtrim 1.0.1

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25701309.svg)](https://doi.org/10.5281/zenodo.25701309)

PDKtrim makes ngspice simulations in xschem start faster by giving ngspice a copy of the PDK model library that
holds only what the netlist uses. Results do not change: printed values match in every digit, `.raw` files match
byte for byte, and a Monte Carlo run with the same seed gives the same samples.

![PDKtrim menu in xschem](docs/menu.png)

## Why

PDK model libraries hold hundreds of devices and, in SKY130, dozens of corners. ngspice reads them at every start
and at every `reset` of a Monte Carlo loop. When the circuit is small, that load is most of the simulation time.

Measured on the author's PC (ngspice-47, SKY130 as used by xschem):

| Simulation | Full PDK | Trimmed |
|---|---|---|
| 5-transistor OTA: 100-sample mismatch Monte Carlo + ac + tran | 6.5 s | 0.97 s |
| SKY130 combined, one `.op` | 2.8 s | 0.02 s |
| Long post-layout transient | 229 s | 210 s |

It helps most with SKY130 and with many short simulations: Monte Carlo, sweeps, corners. It helps little when one
long simulation dominates, or with GF180 and IHP (single section). With ngspice-48 (in development) SKY130
combined loads fast and the gain shrinks; SKY130 binned still went from 1.5 s to 0.03 s per run on a test machine.

## How it stays exact

PDKtrim asks ngspice itself to expand the `.lib` section (`.libsave`), then keeps:

1. the subcircuits and `.model` cards the netlist uses, with everything they depend on;
2. every `.param` that draws random numbers (`agauss`, `gauss`, `aunif`, `unif`, `limit`);
3. every `.param` that uses those directly.

Points 2 and 3 keep the random sequence of ngspice unchanged, so Monte Carlo samples are identical. If something
cannot be trimmed safely (no `.lib` line, an included file with its own `.lib`, a device without a definition,
encrypted models, ngspice older than 41), PDKtrim simulates the netlist as it is and says so. It never modifies
your netlist or the PDK.

## Requirements

Linux or WSL, xschem (tested with 3.4.4 and a current build), ngspice 41 or later, Python 3.8 or later.
No other packages.

## Install

`install_pdktrim.py` is a single file with everything inside; nothing else from this repository is needed.

1. Get it, with git or by downloading `install_pdktrim.py` from GitHub (Raw button):

   ```bash
   git clone https://github.com/Orlando-Palma/PDKtrim.git ~/PDKtrim
   ```

2. Go to the folder you open xschem from, the one with your project's `xschemrc`:

   ```bash
   cd PATH/TO/YOUR/XSCHEM/PROJECT
   ```

3. Run the installer:

   ```bash
   python3 ~/PDKtrim/install_pdktrim.py
   ```

4. Close and reopen xschem: a **PDKtrim** menu appears next to Simulation.

If that folder has no `xschemrc`, the installer looks for one and lists what it found; choose with
`--xschemrc PATH`. It keeps a copy of your file as `xschemrc.before_pdktrim`. To update PDKtrim, get the new
`install_pdktrim.py` and run it again: your settings are kept.

## Use

1. **PDKtrim > Trim PDK for this schematic** (optional): shows what is kept and fills the cache.
2. **PDKtrim > Substitute full PDK with trimmed in**: tick *xschem Simulate button* and/or the
   *pdktrim-ngspice command in the terminal*. The menu label changes to **PDKtrim (on)**.
3. Simulate as usual. Each simulation trims again from the current netlist, from the cache, in tenths of a
   second.

**PDKtrim > Estimate savings for 1000 simulations** runs your simulation twice with each library, checks that
results are identical and extrapolates the time saved.

If xschem's default simulator does nothing when you press Simulate, `xterm` is probably not installed: choose
**Ngspice batch** in *Simulation > Configure simulators and tools*.

## Demos

`demos/` holds the same OTA for SKY130, GF180 and IHP SG13G2, with a mismatch Monte Carlo, an ac and a tran
analysis, and two graphs. Open each from its PDK's xschem environment. After simulating, Ctrl+click a green arrow
to load the results into the graphs.

![Demo graphs after simulating](docs/demo_graphs.png)

## Tests

The installer also installs a test suite that compares full and trimmed libraries on a synthetic PDK, on
the PDKs it finds (SKY130, GF180, IHP) and on your own netlists:

```bash
python3 ~/.local/share/pdktrim/test_pdktrim.py --detect
python3 ~/.local/share/pdktrim/test_pdktrim.py --with-binned
python3 ~/.local/share/pdktrim/test_pdktrim.py --netlist PATH/cell.spice
```

To time full against trimmed on the PDKs you have (A: one `.op`; B: four analyses; C: Monte Carlo in one process;
D: separate processes), and see after how many runs the trim pays off:

```bash
python3 benchmark/benchmark_pdktrim.py --quick
python3 benchmark/benchmark_pdktrim.py
```

Validation so far:

- **Author's PC, version 1.0.1 (27 Dec 2026):** 97 PASS, 0 FAIL, 1 INVALID. It ran with ngspice 42 and 47 on three
  SKY130 versions (combined) plus SKY130 binned, GF180 and IHP, including the IHP MOS devices through OSDI. The
  INVALID is the IHP MOS test with ngspice-42, which cannot load the OSDI files even with the full library.
- **Author's own netlists:** five of them, two post-layout, all identical.
- **Clean install on a test machine (27 Dec 2026):** 66 PASS, 0 FAIL, with ngspice 47 and 48-dev on PDKs
  installed under `$PDK_ROOT`. The 6 INVALID are an old SKY130 that ngspice-48 rejects even with the full library.

## Limitations

- ngspice only. Xyce, CACE and other tools that call ngspice on their own are not substituted.
- No encrypted models.
- Verify the final results of a design with the full library.

## Uninstall

```bash
python3 install_pdktrim.py --remove --xschemrc PATH/xschemrc
```

This removes the block from that `xschemrc`, the program, the cache and the `pdktrim-ngspice` command.

The full manual is `MANUAL.txt`, also available from **PDKtrim > Help**.

## Repository layout

| Path | What it is |
|---|---|
| `install_pdktrim.py` | Single-file installer, built from `src/`, `MANUAL.txt` and `tools/installer_base.py` |
| `src/pdktrim.py` | The trimmer: command line, cache, comparison and the ngspice wrapper |
| `src/pdktrim.tcl` | The xschem menu and the substitution in Simulate |
| `src/bin/pdktrim-ngspice` | Wrapper used in place of `ngspice` |
| `src/test_pdktrim.py` | Test suite (installed with the program) |
| `MANUAL.txt` | User manual (shown by PDKtrim > Help) |
| `benchmark/benchmark_pdktrim.py` | Timing benchmark, full against trimmed |
| `demos/` | Demo schematics and the scripts that generate them |
| `docs/DESIGN_NOTES.md` | Background, prior art, measurements, design decisions and validation history |
| `tools/` | Installer base and the script that builds `install_pdktrim.py` |

## Development

After changing anything in `src/` or `MANUAL.txt`, rebuild the installer and run the synthetic tests:

```bash
python3 tools/build_installer.py
python3 src/test_pdktrim.py --synthetic-only --pdktrim src/pdktrim.py
```

`src/` uses only the Python standard library and must stay compatible with Python 3.8.

## How to cite

If PDKtrim helps your work, please cite the archived release:

> Palma León, O. A. (2026). *PDKtrim: PDK model libraries trimmed to the devices an ngspice netlist uses* (Version 1.0.1) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25701309

GitHub's "Cite this repository" button gives the same citation in BibTeX and APA from `CITATION.cff`.

## License

MIT. See `LICENSE`.

Author: Orlando Arturo Palma León.
