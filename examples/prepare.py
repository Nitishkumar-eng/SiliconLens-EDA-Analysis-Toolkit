"""Refresh the measured FIFO grid and assemble the offline example."""

import json
from pathlib import Path

from siliconlens.engine import digest
from siliconlens.sweep import sweep

base = Path(__file__).resolve().parent
src = json.loads((base / "sources.json").read_text())
fifo = src["sync.v"]
grid = sweep(
    base / "sync.v",
    "sync_fifo",
    base / "grid",
    [8, 16],
    [4, 8, 16],
    fifo["repo"],
    fifo["commit"],
)
runs = []
for r in json.loads(grid.read_text())["runs"]:
    r.update(path=fifo["path"], file="grid/" + r["file"])
    runs.append(r)


def add(file, name, design, fmt="eda", **extra):
    runs.append(
        dict(
            src[file],
            file=file,
            id=name,
            design=design,
            format=fmt,
            sha256=digest((base / file).read_bytes()),
            **extra,
        )
    )


contexts = {
    "INT8": dict(
        technology="Nangate45",
        stage="routed SPEF",
        corner="typical",
        constraints="physical/run.sh • 10 ns • same pinned flow",
        workload="256 packets sparse activation 4/0/0/0",
        activity="gate VCD tb/dut after reset",
        tools={"OpenROAD": "26Q4-2853-g93e80ffb10"},
    ),
    "NoC": dict(
        technology="Nangate45",
        stage="mapped",
        corner="typical",
        constraints="physical/constraints.sdc • 10 ns • 0.1 ns uncertainty",
        workload="static timing only",
        tools={"Yosys": "0.52", "OpenSTA": "2.0.17"},
    ),
    "Quad": dict(
        technology="RTL",
        stage="simulation",
        corner="digital",
        constraints="cycle-accurate • 10 ns",
        workload="exchange 64 rounds",
        tools={"Verilator package": "5.48.0"},
    ),
}
add("base.rpt", "Baseline", "INT8", context="INT8")
add("isolated.rpt", "Operand isolation", "INT8", context="INT8")
add("fixed.csv", "Fixed packets", "Quad", "exchange", context="Quad")
add("quad.csv", "Compact packets", "Quad", "exchange", context="Quad")
add(
    "noc.csv",
    "Router",
    "NoC",
    "table",
    context="NoC",
    parameters=["virtual_channels", "depth"],
    columns={
        "area_um2": "cell_area_um2",
        "setup_ns": "setup_slack_ns",
        "period_ns": "period_estimate_ns",
    },
)
add("router.rpt", "2 VC × 4 slots", "Router path", stage="mapped")
add("cache.rpt", "Cache placement", "L1", stage="placed")
add("uvm.txt", "Clean test", "L1", stage="UVM")
add("dma.md", "Ping-pong DMA", "Pravaha", "dma")
add("dft.json", "Stuck-at coverage", "DFT", "coverage")
add("cpu.txt", "Tournament", "RV32I", technology="XC7")
add("apb.txt", "Bridge and peripherals", "APB4", technology="XC7")
add("async.txt", "PDR proofs", "Async FIFO")
add("sim.txt", "Verilator log extract", "Quad", stage="simulation")
add("vip.txt", "Seed 17 trace", "AXI VIP", "trace")
spec = dict(
    contexts=contexts,
    runs=runs,
    compare=[
        dict(
            before="Baseline",
            after="Operand isolation",
            limits=dict(area_um2=2, power_mw=2, setup_ns=0.05, hold_ns=0.005),
        ),
        dict(
            before="Fixed packets",
            after="Compact packets",
            limits=dict(cycles=2, stall_core_cycles=2),
        ),
    ],
    pareto=[
        dict(context="NoC", keys=["area_um2", "period_ns"]),
        dict(context="INT8", keys=["area_um2", "power_mw", "setup_ns"]),
    ],
)
(base / "portfolio.json").write_text(
    json.dumps(spec, indent=2, ensure_ascii=False) + "\n"
)
