"""Synthesize a Cartesian grid and produce a self-contained manifest."""

import json
import os
import re
import subprocess
from pathlib import Path

from .engine import digest


def sweep(rtl, top, out, widths, depths, repo, commit):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    rtl = Path(rtl).resolve()
    if not re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", top):
        raise ValueError("Invalid module")
    for values, minimum in [(widths, 1), (depths, 2)]:
        if not values or len(values) != len(set(values)) or min(values) < minimum:
            raise ValueError("Invalid grid")
    script = Path(__file__).with_name("sweep.tcl")
    version = subprocess.check_output(["yosys", "-V"], text=True).strip()
    env = dict(
        os.environ,
        LENS_RTL=str(rtl),
        LENS_OUT=str(out),
        LENS_TOP=top,
        LENS_WIDTHS=",".join(map(str, widths)),
        LENS_DEPTHS=",".join(map(str, depths)),
    )
    subprocess.run(["yosys", "-q", "-c", str(script)], env=env, check=True, timeout=300)
    runs = []
    for w in widths:
        for d in depths:
            name = f"w{w}d{d}.txt"
            runs.append(
                dict(
                    id=f"{top} {w} × {d}",
                    repo=repo,
                    commit=commit,
                    path=rtl.name,
                    design=top,
                    stage="generic synthesis",
                    file=name,
                    tools={"Yosys": version},
                    parameters={"DATA_WIDTH": w, "DEPTH": d},
                    sha256=digest((out / name).read_bytes()),
                    rtl_sha256=digest(rtl.read_bytes()),
                    script_sha256=digest(script.read_bytes()),
                )
            )
    target = out / "manifest.json"
    target.write_text(json.dumps(dict(runs=runs), indent=2) + "\n")
    return target
