"""Compare compiled and Python battles in separate interpreter processes."""
import argparse
import hashlib
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--compiled", action="store_true")
    args = parser.parse_args()
    if args.compiled:
        sys.path.insert(0, str(Path(__file__).resolve().parent / ".native-engine"))
    import two_tone, rune_combat, enemy_controller, rating_runner, runes
    if args.compiled:
        import _twotone_batch
        native_dir = Path(__file__).resolve().parent / ".native-engine"
        for module in (two_tone, rune_combat, enemy_controller, rating_runner, runes, _twotone_batch):
            if Path(module.__file__).resolve().parent != native_dir:
                raise RuntimeError("Compiled module was not loaded: " + module.__name__)
    from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
    from runes import balanced_runes, equip_runes

    names = tuple(CHARACTER_FACTORIES)
    digest = hashlib.sha256()
    for offset in range(len(names)):
        allies = tuple(equip_runes(CHARACTER_FACTORIES[n](), balanced_runes(
            ("aftermath", "aftermath", "thorns", "thorns"), offset)).unit
            for n in (names[(offset + j) % len(names)] for j in range(4)))
        for label in ("monkeys", "tiger_unicorn_monkey_goblin", "bear_unicorn_goblin_slime"):
            enemies = PHASE1_LINEUPS[label]
            for profile in rating_runner.TEST_PROFILES:
                expected = []
                for seed in (0, 7):
                    result = rating_runner.run_weighted_battle(
                        allies, enemies, profile, seed=seed, outcome_only=True, include_state=True)
                    digest.update(json.dumps(result, sort_keys=True).encode())
                    expected.append(result["outcome"] == "ally_victory")
                if args.compiled:
                    actual = _twotone_batch.battle_values(allies, enemies, profile, (0, 7))
                    if actual != expected:
                        raise RuntimeError("Compiled batch results differ")
    print(digest.hexdigest())


if __name__ == "__main__":
    main()
