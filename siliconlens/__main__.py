import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .engine import analyze, archive, read_manifest
from .report import alerts, render
from .sweep import sweep


def main():
    cli = argparse.ArgumentParser(prog="siliconlens")
    sub = cli.add_subparsers(dest="action", required=True)
    report = sub.add_parser("report")
    report.add_argument("manifest")
    report.add_argument("--gate", action="store_true")
    grid = sub.add_parser("sweep")
    grid.add_argument("rtl")
    grid.add_argument("--top", default="sync_fifo")
    grid.add_argument("--depths", nargs="+", type=int, default=[4, 8, 16])
    grid.add_argument("--widths", nargs="+", type=int, default=[8, 16])
    for k in ["repo", "commit"]:
        grid.add_argument("--" + k, required=True)
    hist = sub.add_parser("history")
    hist.add_argument("repo")
    for p in (report, grid, hist):
        p.add_argument("--out", type=Path, default=Path("build"))
    args = cli.parse_args()
    db = args.out / "history.sqlite"
    if args.action == "history":
        if not db.exists():
            cli.error("Run report first")
        with sqlite3.connect(db) as conn:
            for sha, name, data in conn.execute(
                "SELECT revision,name,data FROM runs WHERE repo=? ORDER BY rowid",
                (args.repo,),
            ):
                print(sha, name, json.loads(data)["metrics"])
        return 0
    if args.action == "sweep":
        manifest = sweep(
            args.rtl,
            args.top,
            args.out / "grid",
            args.widths,
            args.depths,
            args.repo,
            args.commit,
        )
    else:
        manifest = args.manifest
    results = analyze(*read_manifest(manifest))
    render(results, args.out)
    archive(db, results)
    flags = list(alerts(results))
    print(
        len(results["runs"]),
        "records |",
        len(flags),
        "alerts |",
        args.out / "index.html",
    )
    for flag in flags:
        print("ALERT", flag)
    return 1 if flags and getattr(args, "gate", False) else 0


if __name__ == "__main__":
    sys.exit(main())
