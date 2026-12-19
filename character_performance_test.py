"""Run the Phase 1 Character Performance Test using four-piece Rune sets only."""
from pathlib import Path

from phase1_balance_benchmark import main


if __name__ == "__main__":
    main(default_view="character", full_sets_only=True,
         default_report=Path("Reports/phase1-character-performance.json"))
