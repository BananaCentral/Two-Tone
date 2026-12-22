"""Compare cold shortlist reports produced with the same benchmark configuration."""
import argparse
import gzip
import json
from pathlib import Path
from statistics import mean


def compare(rust, reference):
    for field in ("seeds", "selection_seeds", "scoring_seeds", "formations",
                  "stat_shortlists_by_build", "candidate_battles"):
        if rust[field] != reference[field]:
            raise ValueError(f"Benchmark configurations differ: {field}")
    characters = {}
    for name, row in rust["character_ratings"].items():
        other = reference["character_ratings"][name]
        builds = row["winning_builds_by_team"]
        reference_builds = other["winning_builds_by_team"]
        characters[name] = {
            "rust_win_rate": row["win_rate"], "python_win_rate": other["win_rate"],
            "difference_pp": round(row["win_rate"] - other["win_rate"], 2),
            "matching_selected_builds": sum(build == reference_builds[team] for team, build in builds.items()),
            "team_contexts": len(builds),
        }
    return {
        "rust_seconds": rust["elapsed_seconds"], "python_seconds": reference["elapsed_seconds"],
        "speedup": round(reference["elapsed_seconds"] / rust["elapsed_seconds"], 2),
        "mean_absolute_character_difference_pp": round(mean(abs(x["difference_pp"]) for x in characters.values()), 2),
        "characters": characters,
        "note": "Independent RNG implementations and five scoring seeds can change selections. "
                "This comparison does not establish statistical equivalence.",
    }


def read_report(path):
    if path.suffix == ".gz":
        with gzip.open(path, "rt") as stream:
            return json.load(stream)
    return json.loads(path.read_text())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rust", type=Path)
    parser.add_argument("python", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(read_report(args.rust), read_report(args.python)), indent=2))
