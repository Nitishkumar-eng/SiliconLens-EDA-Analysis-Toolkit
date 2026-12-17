# ![SiliconLens · EDA Analysis Toolkit · 11 source repositories](docs/overview.svg)

[![SiliconLens CI](https://github.com/Nitishkumar-eng/SiliconLens-EDA-Analysis-Toolkit/actions/workflows/verify.yml/badge.svg)](https://github.com/Nitishkumar-eng/SiliconLens-EDA-Analysis-Toolkit/actions/workflows/verify.yml) [![MIT](https://img.shields.io/badge/license-MIT-087f70)](LICENSE) [![Python](https://img.shields.io/badge/python-3.10%2B-214869)](pyproject.toml)

**[See which PPA comparisons the toolkit rejects](#what-the-example-reveals)**  
[Import a design](#add-a-design) · [Quick start](#quick-start) · [Engineering portfolio](https://github.com/Nitishkumar-eng)

SiliconLens turns digital implementation and verification reports into a searchable engineering review. It checks whether two runs are comparable, locates timing violations and records the evidence behind each decision.

**[Download the standalone dashboard](https://github.com/Nitishkumar-eng/SiliconLens-EDA-Analysis-Toolkit/raw/refs/heads/main/dashboard.html)** and open the saved HTML locally. The dashboard works offline. [Experiment manifest](examples/portfolio.json) · [Source commits](examples/sources.json) · [Tests](tests/test_toolkit.py)

### What the example reveals

| Question | Measured result | Decision |
|---|---|---|
| Did operand isolation help the INT8 accelerator? | Area fell from 11,410 to 11,369 µm². Routed power rose from 0.8029834 to 0.8311893 mW. | **Flag +3.51% power** against a 2% budget. Choose the baseline for this sparse trace if power matters most. |
| Did compact packets help the multicore SoC? | Across eight matched exchange cases, elapsed cycles fell from 41,904 to 35,295. | **15.77% fewer cycles**. Frequency and energy remain unmeasured. |
| Which router minimizes area and period? | One VC with depth two uses 9,946.804 µm² and has a 2.66876 ns estimated period. | It dominates the six points on those axes. Check throughput and buffering requirements separately. |

The two INT8 variants are both Pareto-optimal on area, power and setup slack. The smaller implementation trades away power and timing margin. The routed power reports each list two unannotated pins.

## Quick start

Python 3.10+ is sufficient for the offline review. No web server or database service is needed.

```bash
git clone https://github.com/Nitishkumar-eng/SiliconLens-EDA-Analysis-Toolkit.git
cd SiliconLens-EDA-Analysis-Toolkit
python3 -m unittest discover -s tests -v
python3 -m siliconlens report examples/portfolio.json
python3 -m siliconlens history Nitishkumar-eng/Multi-Core-RISC-V-NoC-SoC
```

Open `build/index.html`. Filter the ledger by project, metric or revision, expand a record for its source and hash, or print to PDF. The same run writes `build/metrics.json` and `build/history.sqlite`. Install the CLI with `python3 -m pip install .` to use `siliconlens` outside this checkout.

### Architecture

```mermaid
flowchart TD
  A["Yosys + Tcl grid"] --> D["Report adapters"]
  B["OpenSTA / OpenROAD"] --> D
  C["Verilator / UVM / formal"] --> D
  D --> E["Metrics, paths and source hashes"]
  M["Commit and experiment manifest"] --> E
  E --> F["Compatibility checks"]
  F --> G["Deltas and Pareto analysis"]
  G --> H["SQLite history"]
  G --> I["CI gate"]
  G --> J["Offline HTML and JSON"]
```

## Eleven hardware repositories

The [offline dataset](examples/) contains 26 records. Ten projects contribute previously generated evidence. The synchronous FIFO contributes fresh synthesis results from the pinned RTL. Source commits locate artifacts and can be later than the commit that ran the tool. These are analysis tests, and only the FIFO synthesis is rerun here.

| Project | Evidence | Extracted measurement |
|---|---|---|
| Synchronous FIFO | [RTL](examples/sync.v) and [Tcl sweep](siliconlens/sweep.tcl) | 8/16-bit widths × 4/8/16 entries, 115–635 generic cells |
| Pravaha AXI4 DMA | [Buffer experiment](examples/dma.md) | 1,205 → 839 cycles across four seeds |
| Asynchronous FIFO | [Formal log](examples/async.txt) | Two ABC PDR proof messages |
| AXI4 UVM VIP | [Seed 17](examples/vip.txt) | 51 consecutive trace samples, a continuity check only |
| INT8 accelerator | [Baseline](examples/base.rpt) and [isolation](examples/isolated.rpt) | Post-route area, setup/hold paths, VCD activity and power |
| AXI4-Lite to APB4 | [XC7 synthesis](examples/apb.txt) | 344 estimated logic cells |
| RISC-V processor | [XC7 synthesis](examples/cpu.txt) | 3,280 estimated logic cells |
| Scan / ATPG | [Fault summary](examples/dft.json) | 245 of 248 faults detected, 3 untestable |
| RISC-V L1 | [Placement](examples/cache.rpt) and [UVM](examples/uvm.txt) | Setup slack and clean test totals, with a labeled negative control |
| NoC router | [Six points](examples/noc.csv) and [OpenSTA path](examples/router.rpt) | Area, period and worst reported path |
| Multicore RISC-V NoC | [Earlier](examples/fixed.csv) and [later](examples/quad.csv) revisions, [Verilator extract](examples/sim.txt) | Matched exchange cycles, stalls and simulation finishes |

## Add a design

Use [portfolio.json](examples/portfolio.json) as a template. A minimal report manifest looks like this.

```json
{
  "runs": [{
    "id": "Baseline",
    "design": "INT8",
    "repo": "Nitishkumar-eng/Energy-Efficient-INT8-Neural-Network-Accelerator",
    "commit": "e242c47086567d179271debc8c454e4b359d74f4",
    "path": "ppa/routed-baseline.txt",
    "file": "examples/base.rpt",
    "time_unit": "ns"
  }]
}
```

Save the example as `review.json` at the repository root. Run `python3 -m siliconlens report review.json --out review`. The source path refers to the upstream revision. The file path is relative to the manifest. Each run needs a unique ID. An optional sha256 pins the report bytes. Keep separate analysis stages in separate files.

- **Report formats.** The default eda reader handles the supplied Yosys, OpenSTA, OpenROAD, ABC, Verilator and UVM text formats. The table reader maps CSV columns and parameters. The coverage, trace, dma and exchange adapters target the included schemas. Supply ps, ns or us for timing. Power needs an explicit W, Watts, mW or uW header.
- **Timing.** Max and min paths represent setup and hold. The dashboard lists endpoints, group, slack and the largest reported incremental delay. The latter can include an external delay. The tool cannot reconstruct unreported paths or prove full timing coverage.
- **Comparability.** Give both records a common context with design, technology, corner, stage, constraints, workload and tools. Power also needs the same activity method. Match repository, requested metrics and versions. Distinct or missing fields block a comparison. Use hashes of constraints, libraries and workload inputs where available. Metadata is user-declared and should be reviewed. Unversioned inputs remain viewable.
- **Regression budgets.** Add a compare entry with before and after IDs and explicit limits, for example `{"area_um2":2,"power_mw":2,"setup_ns":0.05}`. Timing limits are absolute ns. Other limits are percentages of baseline magnitude. Any worsening from zero triggers an alert. Setup/hold slack, coverage_pct and throughput are maximized. Other objectives are minimized.
- **Pareto sets.** Specify a context and at least two keys in pareto. Points with detected failures are excluded. Domination requires no worse performance on every selected objective and strict improvement on one. Ties remain. The plot shows the first two dimensions and colors reflect all selected dimensions.
- **History.** Reuse the same output directory to accumulate revisions. SQLite deduplicates identical records by content hash and retains analyses with ingestion timestamps. History shows ingestion order. Choose explicit revision pairs in the manifest. The exchange adapter also checks a signature of seeds, workers, routing, packet counts and result words.

### CI gate

```bash
python3 -m siliconlens report examples/portfolio.json --gate
```

The sample deliberately exits **1** after reporting the real INT8 regression. Normal report mode exits 0 on successful analysis. Gated runs fail on flagged deltas, blocked pairs, negative slack, explicit path violations, nonzero routing violations and recognized verification errors. Invalid inputs also fail the command. The [workflow](.github/workflows/verify.yml) asserts the expected alert and uploads the reports. For production data run the gate directly and preserve artifacts even on failure.

### Reproduce the Tcl sweep

Install Debian trixie Yosys 0.52-2 with Tcl support. Run `make sweep` to regenerate the example manifests and FIFO statistics, followed by `make demo`. For another single-file Verilog module exposing DATA_WIDTH and DEPTH, use the sweep command with the matching repository and commit.

```bash
python3 -m siliconlens sweep examples/sync.v --top sync_fifo \
  --repo Nitishkumar-eng/Synchronous-FIFO --commit 905ee81fbe881f7ed37d5579e5a05e8c7895df28 \
  --widths 8 16 --depths 4 8 16 --out fifo-review
```

Each combination restores the original parsed design before applying parameters, runs generic synthesis without ABC and requires a clean structural check. Generic cell counts do not measure silicon area. The flow records tool version and hashes of the script, RTL and individual reports.

[MIT license](LICENSE)
