"""Compare Rust and Python rating distributions on matched base-stat teams."""
import argparse
import json
import math
from pathlib import Path
import subprocess
from statistics import mean

from policy_probe import (CHARACTER_FACTORIES, ENCOUNTERS, PHASE1_LINEUPS, TEAMS,
                          battle_result, policy)
from runes import Rune, equip_runes

ROOT = Path(__file__).resolve().parents[2]


def wilson(wins, count):
    z = 1.96
    p = wins / count
    denominator = 1 + z * z / count
    center = (p + z * z / (2 * count)) / denominator
    radius = z * math.sqrt(p * (1 - p) / count + z * z / (4 * count * count)) / denominator
    return center - radius, center + radius


LOADOUTS = {
    "mixed": ("sharpness", "sharpness", "thorns", "thorns"),
    "stats_only": ("amplify", "recycle", "unity", "thorns"),
    "sharpness": ("sharpness",) * 4,
    "thorns": ("thorns",) * 4,
}


def compare(binary, count, loadout="mixed", all_formations=False):
    if count < 2:
        raise ValueError("At least two seeds are required")
    encounters = tuple(PHASE1_LINEUPS) if all_formations else ENCOUNTERS[1:]
    if loadout not in LOADOUTS:
        raise ValueError("Unknown loadout")
    output = subprocess.check_output([str(binary), str(count), loadout,
                                      "all" if all_formations else "limited"], text=True)
    rust = {}
    for line in output.splitlines():
        team, encounter, profile, seed, outcome, turns = line.split()
        key = int(team), int(encounter), profile
        rust.setdefault(key, {})[int(seed)] = (outcome == "win", int(turns))
    rows = []
    for ti, team in enumerate(TEAMS):
        equipment = [Rune(s, ("hp", "attack", "speed", "physical_defense")) for s in LOADOUTS[loadout]]
        allies = tuple(equip_runes(CHARACTER_FACTORIES[name](), equipment).unit for name in team)
        for ei, encounter in enumerate(encounters):
            for profile in policy.TEST_PROFILES:
                results = rust[ti, ei, profile]
                if set(results) != set(range(count)):
                    raise ValueError("Rust probe returned incomplete seed coverage")
                py = [battle_result(allies, PHASE1_LINEUPS[encounter], profile, seed)
                      for seed in range(count)]
                rw = sum(win for win, _ in results.values())
                pw = sum(win for win, _ in py)
                rp, pp = rw / count, pw / count
                rl, rh = wilson(rw, count)
                pl, ph = wilson(pw, count)
                delta = rp - pp
                lower = delta - math.hypot(rp - rl, ph - pp)
                upper = delta + math.hypot(rh - rp, pp - pl)
                rows.append({"team": team, "encounter": encounter, "profile": profile,
                             "seeds": count, "rust_wins": rw, "python_wins": pw,
                             "rust_minus_python_pp": round(100 * delta, 2),
                             "approx_95pct_interval_pp": [round(100 * lower, 2),
                                                          round(100 * upper, 2)],
                             "rust_mean_turns": round(mean(t for _, t in results.values()), 2),
                             "python_mean_turns": round(mean(t for _, t in py), 2)})
    return {"scope": f"Fixed {loadout} loadout; {len(encounters)} formations. Different RNGs.",
            "interval_method": "Approximate independent-proportion Wilson difference interval",
            "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=ROOT / "reborn/target/release/examples/rating_probe")
    parser.add_argument("--seeds", type=int, default=100)
    parser.add_argument("--loadout", choices=LOADOUTS, default="mixed")
    parser.add_argument("--all-formations", action="store_true")
    args = parser.parse_args()
    print(json.dumps(compare(args.binary.resolve(), args.seeds, args.loadout, args.all_formations), indent=2))
