# model-routing-lab

Route cheap where you can, spend where you must — and make every agent output
schema-valid. W06D4 of a 22-week AI engineering sprint.

Two production levers on Claude Haiku 4.5 + Sonnet 4.6:
1. **Model routing** — a cheap classifier sends easy tasks to Haiku, hard tasks to Sonnet.
2. **Structured outputs** — native constrained decoding guarantees schema-valid JSON.

---

## What it does

**A) Routing (3-way).** A Haiku classifier labels each task `simple` / `hard` (via a
structured decision), then routes per `routing_config.yaml` (simple→Haiku,
hard→Sonnet). Compared against **all-Haiku** (accuracy floor) and **all-Sonnet**
(cost ceiling). The win: capture ~Sonnet accuracy at ~Haiku cost.

**B) Structured outputs.** Every classifier + executor emits JSON via
`output_config.format` (native constrained decoding) → guaranteed schema-valid.
The router literally can't function without this — a prose classification can't be
routed on.

**C) Schema-violation test.** Same tasks, naive "return JSON" prompting vs native
structured. Naive scored two ways: **strict** (plain `json.loads` — what real
consumers do) and **lenient** (regex recovery). Native → ~0 except the documented
edges (`stop_reason: max_tokens` truncation, `refusal`).

## Datasets (`datasets.py`, pluggable via `--dataset`)

**`mixed_v1`** (24 tasks) — original benchmark: classify/extract + 3–4 step
reasoning. First-run finding: the 3–4 step tasks were hard for **both** models
(no Haiku-vs-Sonnet gap), so routing to Sonnet added cost without accuracy →
routing didn't pay. Kept for the record.

**`capability_gap`** (16 tasks) — research-backed, targets where Haiku 4.5 actually
trails Sonnet 4.6 per 2026 public benchmarks + user reports:
- SWE-bench Verified: Sonnet **79.6%** vs Haiku **73.3%**
- GPQA / graduate reasoning: notable gap
- "5+ logical steps" and "nuanced multi-layered instructions": Haiku loses
  coherence / drops a constraint
- **simple (8):** classify/extract — Haiku should ace.
- **hard (8):** 5+ step reasoning (verified answers) + multi-constraint
  instruction-following (deterministic graders that require ALL constraints met —
  the cleanest cheap separator, since Haiku tends to drop one).

Tasks with a `grader` callable (the constraint tasks) grade every constraint
programmatically; others use substring match. All ground truth hand-verified.

## Files

| File | Role |
|------|------|
| `routing_config.yaml` | **The routing config deliverable** — tier→model map, router model, pricing |
| `tasks.py` | 24-task labeled benchmark, ground truth + hidden difficulty |
| `harness.py` | Router + structured executors + violation test; loads the config |
| `requirements.txt` | `anthropic`, `pyyaml` |

## Run

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...

# research-backed gap dataset (default)
python harness.py --exp all --dataset capability_gap --out results.json

# original dataset (for comparison — routing didn't pay here)
python harness.py --exp all --dataset mixed_v1 --out results_mixed.json

# individually
python harness.py --exp routing --dataset capability_gap --verbose
python harness.py --exp violations --dataset capability_gap
```

Prints a routing cost/accuracy table + the naive-vs-native violation rates; full
metrics to `results.json`. ~150 API calls (~$1–2; Sonnet on the 8 hard tasks is the
priciest part).

## Results

### Routing (two datasets)

| Dataset | all-Haiku | routed | all-Sonnet |
|---------|-----------|--------|------------|
| mixed_v1 | **83%** $0.0086 | 83% $0.0258 | 79% $0.0250 |
| capability_gap | 81% $0.0058 | **88%** $0.0173 | 88% $0.0168 |

- **mixed_v1: no gap** — 3–4 step math is hard for *both*; routing bought nothing,
  all-Haiku won on cost *and* accuracy.
- **capability_gap: gap = 1 task/16** — only `ct1` (no-letter-'e' constraint)
  separated the models. Routing recovered Sonnet's 88% accuracy, but cost 3% *more*
  than all-Sonnet: routing **execution** was ~44% cheaper, yet **router overhead**
  (~45% of routed cost, ~$0.0005/task) erased it.

**Rule:** routing pays only when **per-task cost ≫ router overhead**. On cheap
classify/extract, just use Haiku. And the Haiku 4.5→Sonnet 4.6 gap on gradeable
tasks is small & narrow (precise instruction-following, not reasoning) — validate it
on *your* workload first.

### Structured outputs (capability_gap, Haiku)

| Approach | Violation rate |
|----------|----------------|
| naive JSON, strict parse (`json.loads`) | **81%** (markdown fences) |
| naive JSON, lenient (regex recovery) | 12% (bare array / truncation) |
| **native structured** | **0%** |

Unambiguous win. Caveat: structured guarantees *schema*, not *answer correctness*.
See `NOTES_W06D4.md` for the full analysis.

Ties the week together: **route cheap (D4, *when it pays*) → cache stable (D3) →
externalize state (D2)** = the honest D5 "cut my agent cost" story.
