"""Measure wall time and sampled process-tree RSS for a Linux command.

RSS is summed across the command and its descendants. Shared pages can
therefore be counted more than once. The monitor's own memory is excluded.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time


def process_tree_rss(root):
    processes = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
            fields = stat[stat.rfind(")") + 2:].split()
            parent = int(fields[1])
            resident_pages = int(fields[21])
            processes[int(entry.name)] = (parent, resident_pages)
        except (OSError, ValueError, IndexError):
            continue
    descendants = {root}
    while True:
        expanded = descendants | {pid for pid, (parent, _) in processes.items()
                                  if parent in descendants}
        if expanded == descendants:
            break
        descendants = expanded
    return sum(processes.get(pid, (0, 0))[1] for pid in descendants) * os.sysconf("SC_PAGE_SIZE")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--interval", type=float, default=0.2)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command or args.interval <= 0:
        parser.error("Provide a command and a positive sampling interval")
    start = time.perf_counter()
    child = subprocess.Popen(command)
    peak = samples = 0
    while True:
        peak = max(peak, process_tree_rss(child.pid))
        samples += 1
        status = child.poll()
        if status is not None:
            break
        time.sleep(args.interval)
    result = {"command": command, "exit_code": status,
              "wall_seconds": round(time.perf_counter() - start, 3),
              "peak_summed_rss_mib": round(peak / 2**20, 2),
              "sample_interval_seconds": args.interval, "samples": samples,
              "memory_method": "Sampled sum of process-tree RSS; shared pages may be counted multiple times."}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)
    raise SystemExit(status if status >= 0 else 128 - status)


if __name__ == "__main__":
    main()
