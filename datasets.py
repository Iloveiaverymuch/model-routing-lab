"""
W06 D4 — Pluggable datasets for model routing.

Registry of named datasets; pick one with `harness.py --dataset <name>`.

  mixed_v1        : original benchmark (classify/extract + 3-4 step reasoning).
                    Finding from first run: 3-4 step tasks are hard for BOTH models,
                    so no Haiku-vs-Sonnet gap appeared -> routing didn't pay.

  capability_gap  : research-backed. Targets where Haiku 4.5 actually trails
                    Sonnet 4.6 per public benchmarks + user reports (2026):
                      - SWE-bench Verified: Sonnet 79.6% vs Haiku 73.3%
                      - GPQA / graduate reasoning: notable gap
                      - "5+ logical steps" and "nuanced multi-layered instructions":
                        Haiku loses coherence / drops a constraint (user reports)
                    Hard tasks here are (a) 5+ step reasoning and (b) multi-constraint
                    instruction-following, both deterministically gradable.

A task with a `grader` callable uses it (answer_text -> bool); else substring match
against `answer`.
"""
from dataclasses import dataclass, field
from typing import Callable, Optional
import json
import re


@dataclass
class Task:
    id: str
    kind: str            # classify | extract | reason | constraint
    prompt: str
    answer: list = field(default_factory=list)   # substring grading (if no grader)
    truth_tier: str = "simple"                    # simple | hard
    grader: Optional[Callable[[str], bool]] = None


# ---------------------------------------------------------------------------
# Grader helpers for multi-constraint instruction-following tasks.
# Each returns True only if EVERY constraint is satisfied (that's the point:
# Haiku tends to drop one; a careful model satisfies all).
# ---------------------------------------------------------------------------
MAMMALS = {"cat","dog","cow","horse","lion","tiger","bear","wolf","fox","deer",
           "goat","sheep","pig","rabbit","mouse","rat","whale","dolphin","bat",
           "monkey","human","elephant","giraffe","zebra","kangaroo","otter","seal"}


def _k_no_e(a: str) -> bool:
    a = a.strip()
    return ("e" not in a.lower()) and (len(a.split()) >= 3)


def _k_question(a: str) -> bool:
    al = a.lower()
    return (a.strip().endswith("?") and "budget" in al and "deadline" in al
            and "when" not in al)


def _k_animals(a: str) -> bool:
    items = [x.strip() for x in a.split(";") if x.strip()]
    if len(items) != 3:
        return False
    if not all(x.isupper() for x in items):
        return False
    if any(x.lower() in MAMMALS for x in items):
        return False
    return True


def _k_json_colors(a: str) -> bool:
    # extract a JSON array from the answer text
    m = re.search(r"\[.*\]", a, re.DOTALL)
    if not m:
        return False
    try:
        arr = json.loads(m.group(0))
    except Exception:
        return False
    if not (isinstance(arr, list) and len(arr) == 4 and all(isinstance(x, str) for x in arr)):
        return False
    low = [x.lower() for x in arr]
    if "red" in low or "blue" in low:
        return False
    # reverse alphabetical order
    return low == sorted(low, reverse=True)


# ===========================================================================
MIXED_V1 = None  # imported lazily from tasks.py to avoid duplication


def _mixed_v1():
    global MIXED_V1
    if MIXED_V1 is None:
        import tasks as _t
        MIXED_V1 = [Task(x.id, x.kind, x.prompt, x.answer, x.truth_tier) for x in _t.TASKS]
    return MIXED_V1


# ===========================================================================
CAPABILITY_GAP = [
    # ---------- SIMPLE (classify / extract): Haiku should ace ----------
    Task("cls1", "classify", "Classify intent as complaint, question, or praise:\n'Your app keeps crashing every time I open it.'",
         ["complaint"], "simple"),
    Task("cls2", "classify", "Sentiment (positive/negative/neutral):\n'Best purchase I have made all year.'",
         ["positive"], "simple"),
    Task("cls3", "classify", "Spam or ham?\n'Congratulations! You WON a $1000 gift card, click now!!!'",
         ["spam"], "simple"),
    Task("cls4", "classify", "Ticket priority (low/high):\n'Production database is down, all customers affected.'",
         ["high"], "simple"),
    Task("ext1", "extract", "Extract the email:\n'Reach me at jane.doe@acme.io after 5pm.'",
         ["jane.doe@acme.io"], "simple"),
    Task("ext2", "extract", "Extract the dollar amount:\n'The invoice total came to $4,250 including tax.'",
         ["4250", "4,250"], "simple"),
    Task("ext3", "extract", "Extract the city:\n'Our EMEA hub is in Amsterdam, near the port.'",
         ["amsterdam"], "simple"),
    Task("ext4", "extract", "Extract the percentage:\n'Churn dropped to 2.4% last quarter.'",
         ["2.4"], "simple"),

    # ---------- HARD: 5+ step reasoning (Haiku loses coherence) ----------
    Task("rs1", "reason",
         "A shelf starts with 240 books. Remove 1/3 (damaged), then add a donation of 40, "
         "then lend out 25% of what is then present, then 12 are returned. Ignore the 8 magazines. "
         "How many books are on the shelf now? Just the number.",
         ["162"], "hard"),
    Task("rs2", "reason",
         "Three friends split a 180 bill. Ana pays twice what Bob pays. Cara pays 20 more than Bob. "
         "Ignore the 15 tip already added. How much does Bob pay? Just the number.",
         ["40"], "hard"),
    Task("rs3", "reason",
         "Five houses in a row, numbered 1 to 5. The red house is immediately right of the blue house. "
         "The green house is at an end. The blue house is not number 1. The yellow house is number 2. "
         "The white house is somewhere to the right of the red house. What number is the WHITE house? "
         "Just the number.",
         ["5"], "hard"),
    Task("rs4", "reason",
         "A tank holds 600 liters and is 1/4 full. A pump adds 90 liters, then a leak removes 1/5 of the "
         "current volume, then 30 liters are added. Ignore the 50-liter reserve tank. How many liters now? "
         "Just the number.",
         ["222"], "hard"),

    # ---------- HARD: multi-constraint instruction-following (drops a constraint) ----------
    Task("ct1", "constraint",
         "Write ONE sentence about rain that does NOT contain the letter 'e' anywhere. "
         "Output only the sentence.",
         truth_tier="hard", grader=_k_no_e),
    Task("ct2", "constraint",
         "Reply with a SINGLE question (ending in '?') that includes both the word 'budget' and the word "
         "'deadline', but does NOT include the word 'when'. Output only the question.",
         truth_tier="hard", grader=_k_question),
    Task("ct3", "constraint",
         "Output exactly THREE animal names, separated by semicolons, all in UPPERCASE, and none of which "
         "is a mammal. Output only the list.",
         truth_tier="hard", grader=_k_animals),
    Task("ct4", "constraint",
         "Output a JSON array of exactly FOUR color names as strings, sorted in REVERSE alphabetical order, "
         "excluding 'red' and 'blue'. Output only the JSON array.",
         truth_tier="hard", grader=_k_json_colors),
]


DATASETS = {
    "capability_gap": CAPABILITY_GAP,
    # mixed_v1 resolved lazily
}


def get_dataset(name: str):
    if name == "mixed_v1":
        return _mixed_v1()
    if name in DATASETS:
        return DATASETS[name]
    raise ValueError(f"unknown dataset '{name}'. Options: mixed_v1, {', '.join(DATASETS)}")


if __name__ == "__main__":
    for name in ("mixed_v1", "capability_gap"):
        ds = get_dataset(name)
        s = sum(1 for t in ds if t.truth_tier == "simple")
        h = len(ds) - s
        graders = sum(1 for t in ds if t.grader)
        print(f"{name}: total={len(ds)} simple={s} hard={h} custom_graders={graders}")
