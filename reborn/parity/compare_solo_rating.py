"""Compare individual kits without Rune or teammate interactions."""
import argparse
import json
import math
from pathlib import Path
import subprocess
from statistics import mean

from compare_rating import ROOT, wilson
from policy_probe import CHARACTER_FACTORIES, battle_result, policy


def compare(binary, count):
    if count < 2:
        raise ValueError("At least two seeds are required")
    output = subprocess.check_output([str(binary), str(count)], text=True)
    rust = {}
    for line in output.splitlines():
        name, enemy, profile, seed, win, turns = line.split()
        rust.setdefault((name, enemy, profile), {})[int(seed)] = (bool(int(win)), int(turns))
    rows = []
    for name, factory in CHARACTER_FACTORIES.items():
        for enemy in ("monkey", "tiger", "bear"):
            for profile in policy.TEST_PROFILES:
                results = rust[name, enemy, profile]
                if set(results) != set(range(count)):
                    raise ValueError("Incomplete Rust seed coverage")
                py = [battle_result((factory(),), (enemy,), profile, seed) for seed in range(count)]
                rw, pw = sum(w for w, _ in results.values()), sum(w for w, _ in py)
                rp, pp = rw / count, pw / count
                rl, rh = wilson(rw, count)
                pl, ph = wilson(pw, count)
                delta = rp - pp
                rows.append({"character": name, "enemy": enemy, "profile": profile,
                             "seeds": count, "rust_wins": rw, "python_wins": pw,
                             "rust_minus_python_pp": round(100 * delta, 2),
                             "approx_95pct_interval_pp": [
                                 round(100 * (delta - math.hypot(rp - rl, ph - pp)), 2),
                                 round(100 * (delta + math.hypot(rh - rp, pp - pl)), 2)],
                             "rust_mean_turns": round(mean(t for _, t in results.values()), 2),
                             "python_mean_turns": round(mean(t for _, t in py), 2)})
    return {"scope": "One unruned character versus one enemy; no teammate effects.", "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path,
                        default=ROOT / "reborn/target/release/examples/solo_rating_probe")
    parser.add_argument("--seeds", type=int, default=100)
    args = parser.parse_args()
    print(json.dumps(compare(args.binary.resolve(), args.seeds), indent=2))
