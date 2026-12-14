"""Adapters return numeric metrics, timing paths and detected tool banners."""

import csv
import io
import json
import math
import re

NUM = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"


def paths(text):
    result = []
    for block in re.split(r"(?m)^\s*Startpoint:\s*", text)[1:]:

        def field(name):
            return re.search(rf"(?m)^\s*{name}:\s*(.+)", block)[1].strip()

        match = re.search(rf"({NUM})\s+slack\s+\((MET|VIOLATED)\)", block)
        if not match:
            raise ValueError("Timing path missing slack")
        kind = field("Path Type").split()[0]
        if kind not in ("min", "max"):
            raise ValueError("Unsupported timing path")
        arcs = re.findall(rf"(?m)^\s*({NUM})\s+{NUM}\s+[v^]\s+(.+)", block)
        peak = max(((float(d), pin.strip()) for d, pin in arcs), default=None)
        result.append(
            dict(
                start=block.splitlines()[0].strip(),
                end=field("Endpoint"),
                group=field("Path Group"),
                kind=kind,
                slack=float(match[1]),
                violated=match[2] == "VIOLATED" or float(match[1]) < 0,
                largest_step=peak,
            )
        )
    return sorted(result, key=lambda p: p["slack"])


def parse(text, fmt="eda", time_unit="ns"):
    m, timing = {}, []
    versions = dict(
        re.findall(r"(?m)^(Yosys|OpenROAD|OpenSTA|Verilator)\s+([0-9][^\s,]*)", text)
    )
    if fmt == "eda":
        factor = {"ns": 1, "ps": 0.001, "us": 1000}[time_unit]
        timing = paths(text)
        for p in timing:
            if not math.isfinite(p["slack"]):
                raise ValueError("Nonfinite slack")
            p["slack"] *= factor
            if p["largest_step"]:
                d, pin = p["largest_step"]
                p["largest_step"] = [d * factor, pin]
        for kind, key in [("max", "setup_ns"), ("min", "hold_ns")]:
            values = [p["slack"] for p in timing if p["kind"] == kind]
            summary = re.findall(rf"worst slack {kind}\s+({NUM})", text)
            if values:
                m[key] = min(values)
                if summary:
                    # A rounded WNS can be coarser than individual paths.
                    raw = summary[-1]
                    precision = (
                        10 ** (-len(raw.split(".")[1]))
                        if "." in raw and "e" not in raw.lower()
                        else 0
                    )
                    wns = float(raw) * factor
                    if wns < 0 or m[key] - wns > precision * factor / 2 + 1e-12:
                        m[key] = min(wns, m[key])
            elif summary:
                m[key] = float(summary[-1]) * factor
        for key, pat in [
            ("area_um2", r"Design area\s+(" + NUM + r")\s+um\^2"),
            ("logic_cells", r"Estimated number of LCs:\s*(\d+)"),
            ("cells", r"Number of cells:\s*(\d+)"),
            ("unannotated", r"(?m)^unannotated\s+(\d+)"),
            ("drc", r"Number of violations = (\d+)"),
            ("packets", r"PASS gate-level packets=(\d+)"),
        ]:
            found = re.findall(pat, text)
            if found:
                m[key] = float(found[-1])
        total = re.findall(
            rf"(?m)^Total\s+{NUM}\s+{NUM}\s+{NUM}\s+({NUM})(?:\s|$)", text
        )
        if total:
            units = re.findall(r"Power\s*\(([^)]+)\)", text)
            if len(set(units)) != 1 or units[0] not in ("Watts", "W", "mW", "uW"):
                raise ValueError("Missing or ambiguous power unit")
            m["power_mw"] = (
                float(total[-1])
                * {"Watts": 1000, "W": 1000, "mW": 1, "uW": 0.001}[units[0]]
            )
        if "UVM_" in text:
            normal = text.split("Negative test (+corrupt, one expected mismatch)")[0]
            for name in ("ERROR", "FATAL"):
                counts = re.findall(rf"(?m)^UVM_{name}\s*:\s*(\d+)", normal)
                if not counts:
                    raise ValueError("Missing UVM summary")
                m[name.lower() + "s"] = sum(map(int, counts))
            for key, value in re.findall(r"(requests|hits|evictions)=(\d+)", normal):
                m[key] = int(value)
        if "Verilator" in text or "%Error" in text:
            banner = re.search(r"Verilator (\d+\.\d+)", text)
            if banner:
                versions["Verilator"] = banner[1]
            if "Verilog $finish" in text:
                m["finishes"] = text.count("Verilog $finish")
            failures = len(re.findall(r"(?m)^%Error", text))
            if failures or "Verilog $finish" in text:
                m["sim_errors"] = failures
        if re.search(
            r"(?m)^(?:Property .*failed|Assert failed|ERROR:|FAIL\b|FATAL:)", text
        ):
            m["errors"] = m.get("errors", 0) + 1
        if "Property proved." in text:
            m["proofs"] = text.count("Property proved.")
    elif fmt == "coverage":
        data = json.loads(text)
        m = {k: data[k] for k in ("detected", "faults", "compact", "untestable")}
        if not 0 <= m["detected"] <= m["faults"] or m["faults"] <= 0:
            raise ValueError("Invalid fault counts")
        m["coverage_pct"] = 100 * m["detected"] / m["faults"]
    elif fmt == "dma":
        rows = re.findall(r"(?m)^\| (\d+) \| (\d+) \| (\d+) \| (\d+) \|$", text)
        if rows:
            m = dict(
                seeds=len(rows),
                original_cycles=sum(int(r[1]) for r in rows),
                cycles=sum(int(r[2]) for r in rows),
            )
    elif fmt == "trace":
        cycles = [int(r.split()[1]) for r in text.splitlines() if r.startswith("PAIR ")]
        if not cycles or cycles != list(range(cycles[0], cycles[0] + len(cycles))):
            raise ValueError("Empty or discontinuous trace")
        m["samples"] = len(cycles)
    elif fmt == "exchange":
        rows = [
            r for r in csv.DictReader(io.StringIO(text)) if r["workload"] == "exchange"
        ]
        keys = [(r["workers"], r["routing"], r["seed"]) for r in rows]
        if len(set(keys)) != len(rows) or not rows:
            raise ValueError("Invalid workload set")
        m = {
            k: sum(int(r[k]) for r in rows)
            for k in ("cycles", "packets", "stall_core_cycles")
        }
    else:
        raise ValueError("Unknown adapter " + fmt)
    if not m or not all(math.isfinite(v) for v in m.values()):
        raise ValueError("Missing or nonfinite metrics")
    return m, timing, versions
