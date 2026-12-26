"""Compare joint search repeats with the retained independent-search reference."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import hierarchical_performance as h
import joint_performance as j
from reborn.native_engine import library


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--validation-battles", type=int, default=300)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    library()
    start = perf_counter()
    store = h.Store(None)
    report = {}
    try:
        with h.Hierarchy(store, args.workers, args.validation_battles) as engine:
            for name in ("dylan", "aurora", "zero", "soul"):
                # The old method chooses configurations under its own assumptions.
                # Revalidate its selected builds under the same neutral-ally
                # conditions and fresh seeds used for the joint search.
                legacy = engine.complete((name,), "character")
                key = legacy["character"][name]["key"]
                legacy_rows = store.rows(key, legacy["character"][name]["candidate_count"])
                reference = j.select_teams(legacy_rows)
                candidates = {"independent": [r["candidate"] for r in reference]}
                for seed in (0, 1):
                    candidates[f"joint_{seed}"] = [
                        r["candidate"] for r in j.search(engine, name, seed)["selected"]]
                results = {}
                for method, selected in candidates.items():
                    stage = j.evaluate(engine, "calibration", name, selected,
                        j.matches(args.validation_battles, j.FINAL_START),
                        {"method": method})
                    rows = store.rows(stage["key"], stage["candidate_count"])
                    results[method] = h.average_selected_teams(rows)
                report[name] = results
    finally:
        store.close()
    report["elapsed_seconds"] = round(perf_counter() - start, 3)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
