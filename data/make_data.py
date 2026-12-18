"""Regenerate the synthetic samples and eval set. Deterministic (fixed seeds).

    python data/make_data.py
"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cfa.synth import agreement_text, loan_tape, random_terms  # noqa: E402

NAMES = ["ACORN", "BIRCHWOOD", "CEDAR", "DOGWOOD", "ELM", "FIR", "GINKGO", "HAZEL", "IRONWOOD", "JUNIPER"]
STYLES = ["plain", "formal", "hard"]


def main():
    samples = ROOT / "data" / "samples"
    evalset = ROOT / "evals" / "dataset"
    samples.mkdir(parents=True, exist_ok=True)
    evalset.mkdir(parents=True, exist_ok=True)

    (samples / "consumer_loan_tape_2026-11-30.csv").write_text(loan_tape(random.Random(7)))
    for i, style in enumerate(STYLES):
        t = random_terms(random.Random(100 + i))
        (samples / f"agreement_{style}.txt").write_text(agreement_text(t, style, NAMES[i]))

    gold = {}
    for i in range(30):
        style = STYLES[i % 3]
        t = random_terms(random.Random(1000 + i))
        doc_id = f"doc{i:02d}_{style}"
        (evalset / f"{doc_id}.txt").write_text(agreement_text(t, style, NAMES[i % len(NAMES)]))
        gold[doc_id] = {"style": style, "terms": t}
    (evalset / "gold.json").write_text(json.dumps(gold, indent=2))
    print(f"wrote samples to {samples} and 30 eval agreements to {evalset}")


if __name__ == "__main__":
    main()
