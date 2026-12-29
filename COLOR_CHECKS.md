# Color hardware checks on the fork

This branch holds experiments for the [coverage review](https://vulcandth.github.io/GBEmulatorShootout/hardware.html).
Its test workflow has deployment disabled. Only the adapter changes on
[`codex/fair-test-coverage`](https://github.com/vulcandth/GBEmulatorShootout/tree/codex/fair-test-coverage)
feed the published scores.

## Reproduce the comparisons

The diagnostic workflow takes an emulator and a group in the `test` field.
Select `all` to let the matrix limit each experiment to the applicable emulators.

| Group | What it measures |
| --- | --- |
| `color` | All 94 Color rows with BGB detection off and on, and SameBoy on CGB-C, D and E |
| `controls` | The same rows in BGB at 1× speed with automatic audio and wait-loop detection off, and SameBoy on AGB-A |
| `graphics` | Seven Mealybug cases whose C and D references differ, plus the hardware diagnostic |
| `color-ppu` | Twenty Mealybug cases with both references, using each of the 17 Color adapters |
| `frequency` | Three revision-specific SameSuite frequency tests on the ten PCM runners |
| `registers` | All 57 gated cases and three controls on each of the seven remaining Color runners |
| `monochrome` | GameRoy with three Color-only ROMs and two monochrome controls |

For example, `gh workflow run ci-all.yml --repo vulcandth/GBEmulatorShootout --ref codex/coverage-probes -f emulator=all -f test=frequency` launches the frequency group on the fork. These jobs download and run emulator releases on Windows. No ROM files or emulator code need to change.

## Check stored evidence offline

On Windows with Python and `requirements-core.txt` installed, download each run's artifacts using
`gh run download RUN_ID --repo vulcandth/GBEmulatorShootout --dir runs/RUN_ID`
with the run number in both places. Keep the default artifact names, including `-results`.
Run this from the repository root.

```
python -B audit_color.py --runs runs --out report
```

The script uses the archived run numbers in `RUNS`. Pass `--manifest my-runs.json`
to supply a JSON object with the same keys and your own run numbers.
A group run on all eligible emulators can use the same number under multiple keys.
The original artifacts are subject to GitHub's retention period.

* **color-modes.csv** records the cartridge header, gate, outcomes, and pairwise screenshot comparisons under the project's existing rule.
* **frequency.csv** compares each displayed 16-byte result with the [three SameSuite tables](https://github.com/LIJI32/SameSuite/tree/master/apu/channel_1). The audit checks the tables in the bundled binaries and independently counts the inverted cells. It never reuses a different revision's reference.
* **graphics.csv** identifies which of the two [Mealybug references](https://github.com/mattcurrie/mealybug-tearoom-tests) each capture matches. A D match alone cannot distinguish D from E.
* **color-ppu.csv** reports both matches for each of the 340 extra captures. All 20 ROMs have monochrome headers. Check each adapter's hardware result before drawing conclusions about Color behavior.
* **pcm-audit.csv** tests whether the displayed values are consistent with a constant input. It excludes the divider, audio status and wave RAM portions of the mixed tables and accounts for the [noise tests' shift operations](https://github.com/LIJI32/SameSuite/blob/master/apu/channel_4/channel_4_lfsr.asm). Unknown values are flagged for inspection.

`which.gb` tests a monochrome cartridge. Color-only software must be checked separately.
SameBoy is an independent implementation, so agreement helps diagnose model differences.
Only measurements on verified hardware can establish a new hardware reference.
The audit does not modify the catalog, emulator results, pass images or comparison tolerance.

## Replay the launcher checks

Download the [VBA border captures](https://github.com/vulcandth/GBEmulatorShootout/actions/runs/52423061200)
and [Mode 3 STOP trials](https://github.com/vulcandth/GBEmulatorShootout/actions/runs/52423615136)
using the same folder layout. From the checkout you want to test, run the following
command with the path to the script on this diagnostic branch.

```
python -B replay_launchers.py --runs runs
```

This checks the BGB and mGBA command lines for all 264 cases. It replays 35
VBA windows including 34 native screenshot comparisons and 33 Mode 3 STOP trials
against the current checkout. No emulator process starts during this check.
