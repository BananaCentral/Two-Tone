"""Blast targeting preserves formation order and all tied candidates."""
from pathlib import Path
import subprocess
import sys
import unittest

from cython_bootstrap import build_directory
from two_tone import blast_target_options


def reference_scores(formation, living):
    scores = []
    for uid in living:
        index = formation.index(uid)
        scores.append((uid, sum(other in living for other in
                                formation[max(0, index - 1):index + 2])))
    maximum = max((count for _, count in scores), default=0)
    return tuple(scores), tuple(uid for uid, count in scores if count == maximum)


class BlastTargetTests(unittest.TestCase):
    def test_all_formation_subsets(self):
        for size in range(1, 10):
            formation = tuple(str(i) for i in range(size))
            for mask in range(1 << size):
                living = tuple(uid for i, uid in enumerate(formation) if mask & (1 << i))
                self.assertEqual(blast_target_options(formation, living),
                                 reference_scores(formation, living))
                self.assertEqual(blast_target_options(formation, living[::-1]),
                                 reference_scores(formation, living[::-1]))

    def test_compiled_scores_match_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = """
import sys
sys.path.insert(0, sys.argv[1])
from _twotone_cy_state import blast_scores_fast
from test_blast_targeting import reference_scores
for size in range(1, 10):
    formation = tuple(str(i) for i in range(size))
    for mask in range(1 << size):
        living = tuple(uid for i, uid in enumerate(formation) if mask & (1 << i))
        for order in (living, living[::-1]):
            assert blast_scores_fast(formation, order) == reference_scores(formation, order)
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=Path(__file__).resolve().parent, check=True)
