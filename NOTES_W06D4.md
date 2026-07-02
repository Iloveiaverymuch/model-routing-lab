---
title: W06 D4 — Model routing + structured outputs
sprint: W06D4
day: Thu INTEGRATE
phase: P3-Production
theme: Context eng + cost + structured outputs
type: Building
deliverable: Routing config + schema-validated agents
status: Done
date: 2026-06-18
models: haiku-4-5-20251001 (router+simple) / sonnet-4-6 (hard)
---

# W06 D4 — Model Routing + Structured Outputs

**Objective:** build a router (Haiku for easy ~80%, Sonnet for hard); add structured
outputs (JSON schema) to all agents; test schema violations. **Deliverable: routing
config + schema-validated agents.**

**TL;DR:** Two findings, both honest and slightly counterintuitive.
1. **Routing is oversold for cheap tasks.** The Haiku 4.5 → Sonnet 4.6 accuracy gap
   on gradeable tasks is *small and narrow* (1 task / 16, precise
   instruction-following — NOT multi-step math). Routing recovered Sonnet's accuracy
   (88% vs Haiku 81%) and its *execution* was 44% cheaper than all-Sonnet — but the
   per-task **router overhead ate the saving**, making routing 3% *more* expensive
   overall. Routing pays only when **task cost ≫ router overhead**.
2. **Structured outputs are the unambiguous win.** Native constrained decoding: **0%**
   violations vs **81%** for naive "return JSON" prompting (markdown fences break a
   plain `json.loads`).

---

## 1. What was built (the deliverable)

- **`routing_config.yaml`** — declarative routing policy: router model, tier→model
  map (simple→Haiku, hard→Sonnet), pricing. Config-driven; policy changes need no code.
- **Schema-validated agents** — router + every executor emit via
  `output_config.format` (native structured outputs). The router *requires* this: a
  prose classification can't be routed on.
- **`datasets.py`** — pluggable datasets (`--dataset`): `mixed_v1` (original) and
  `capability_gap` (research-backed). Constraint tasks carry deterministic graders.
- **`harness.py`** — 3-way routing (routed vs all-Haiku vs all-Sonnet) + naive-vs-
  native violation test. Cost accounting with per-model pricing.

## 2. Method

24-task `mixed_v1` then a research-built 16-task `capability_gap`. The second targets
where Haiku 4.5 actually trails Sonnet 4.6 (2026 benchmarks/user reports): SWE-bench
79.6 vs 73.3, GPQA gap, "5+ step reasoning" and "nuanced multi-layered instructions."
Hard tasks = 5+ step reasoning (verified answers) + multi-constraint following
(graders require ALL constraints). A Haiku classifier labels difficulty (structured
`{tier}`) and routes. Deterministic grading throughout. Run on Mac.

## 3. Results

### Routing — two datasets

| Dataset | Config | Accuracy | Cost | Note |
|---------|--------|----------|------|------|
| mixed_v1 | all-Haiku | **83%** | **$0.0086** | cheapest AND most accurate |
| mixed_v1 | routed | 83% | $0.0258 | = Haiku acc, 3× cost |
| mixed_v1 | all-Sonnet | 79% | $0.0250 | *worse* + expensive |
| capability_gap | all-Haiku | 81% | $0.0058 | |
| capability_gap | routed | **88%** | $0.0173 | = Sonnet acc, +3% vs Sonnet |
| capability_gap | all-Sonnet | 88% | $0.0168 | |

- **mixed_v1: no gap.** 3–4 step math is hard for *both*; Sonnet even missed a
  classify. Routing bought nothing. all-Haiku won outright.
- **capability_gap: gap = 1 task.** Only `ct1` (write a sentence with no letter 'e')
  separated them — Haiku fails, Sonnet passes. The 5-step math (`rs1`,`rs4`) was
  hard-for-both; `rs2`,`rs3` easy-for-both. **Multi-step math is not a clean
  Haiku↔Sonnet gap; precise constraint-following is.**

### Routing economics (from capability_gap)

- Routed $0.0173 = **execution $0.0094 + router overhead $0.0078**.
- Routing execution was **~44% cheaper** than all-Sonnet ($0.0094 vs $0.0168).
- But router overhead is **~45% of routed cost** (~$0.0005/task Haiku classify ≈ the
  task cost itself). Net: routing 3% *more* expensive than all-Sonnet.
- **Rule: routing pays only when per-task cost ≫ router overhead.** Tiny
  classify/extract → classifier tax dominates → routing loses despite cheaper exec.
  Flips on expensive tasks (long context / big outputs) — i.e. the D3 caching regime.
- **Router weakness:** under-rates constraint difficulty (labeled ct2/ct3/ct4
  'simple'); caught only ct1. Router accuracy 81% on the gap set.

### Structured outputs (capability_gap, Haiku)

| Approach | Violation rate |
|----------|----------------|
| naive JSON, **strict** parse (`json.loads`) | **81%** (13/16) |
| naive JSON, lenient (regex recovery) | 12% (2/16) |
| **native structured** | **0%** (0/16) |

- Strict failures = markdown ` ```json ` fences that break a normal consumer.
- Lenient failures are the interesting ones: **ct4** emitted a *bare array*
  (obeyed the task's "output only the array" over the wrapper schema); **ct1**
  truncated. Native structured: 0 violations, all `stop_reason: end_turn`.
- **Caveat:** structured guarantees valid *schema*, not correct *answer* (rs1/rs4
  came back as clean JSON but wrong numbers).

## 4. Takeaways

1. **Routing accuracy works; routing economics are conditional.** It recovers the
   capability gap, but only saves money when the task is expensive enough to
   amortize the classifier. For cheap high-volume classify/extract, just use Haiku.
2. **The Haiku 4.5 gap is small and narrow.** On gradeable tasks it showed up only in
   precise instruction adherence, not reasoning. Don't assume the "Sonnet for hard"
   playbook applies to *your* workload — measure it (this lab is that measurement).
3. **Structured outputs are the clear win.** 0% vs 81% strict violations. Make every
   agent emit `output_config.format`; stop writing defensive JSON parsers.
4. **Week arc:** route cheap *(only when it pays)* → cache stable (D3) → externalize
   state (D2). The honest D5 line: cost wins are real but *conditional* — measure
   before you adopt the playbook.

## 5. Open / follow-ups
- Show the routing crossover: re-run on expensive tasks (long-context / large
  outputs) where router overhead amortizes and routing wins on cost. (Deferred.)
- Harden the router's difficulty classifier on constraint-following (it under-rates it).
- The one clean gap task (ct1) suggests the real Haiku weakness is token-level
  constraint precision — a targeted eval axis worth expanding.
