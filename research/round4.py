"""Round 4 (CRT) driver: reuses the round-3 harness with its own variants, alpha and results folder.
  python -m research.round4 --data DIR [--open-holdout]"""
import sys
from pathlib import Path

import research.round3 as R

R.OUT = Path(__file__).resolve().parent / "results" / "round4"
R.NEW_VARIANTS = ["CRT1", "CRT2", "CRT3", "CRT4", "CRT5"]
R.RETESTS = []
R.N_HYPOTHESES = 5
R.ALPHA = 0.05 / 5

if __name__ == "__main__":
    if "--variants" not in sys.argv:
        sys.argv += ["--variants", ",".join(R.NEW_VARIANTS)]
    R.main()
