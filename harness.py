#!/usr/bin/env python3
"""
W06 D4 — Model routing + structured outputs.

Three experiments in one harness:
  A) ROUTING: a cheap Haiku classifier labels each task simple/hard (via structured
     output) and routes simple->Haiku, hard->Sonnet. Compared 3-way against
     all-Haiku (accuracy floor) and all-Sonnet (cost ceiling).
  B) STRUCTURED OUTPUTS: every executor answer is emitted via output_config.format
     (native constrained decoding) -> guaranteed schema-valid.
  C) VIOLATION TEST: same tasks run naive (prompt-only 'return JSON') vs native
     (output_config.format); measure JSON parse / schema violation rate.

Run on Mac (sandbox can't reach the API):
    export ANTHROPIC_API_KEY=sk-ant-...
    python harness.py --exp all --out results.json
"""
from __future__ import annotations
import argparse
import json
import re
import sys
import time

from datasets import get_dataset

HAIKU = "claude-haiku-4-5-20251001"
SONNET = "claude-sonnet-4-6"


def load_config(path="routing_config.yaml"):
    """Load routing policy from YAML. Falls back to built-in defaults if the file
    or PyYAML is missing, so the harness always runs."""
    defaults = {
        "router": {"model": HAIKU, "structured": True},
        "routes": {"simple": HAIKU, "hard": SONNET},
        "pricing": {HAIKU: {"in": 1.0, "out": 5.0},
                    SONNET: {"in": 3.0, "out": 15.0}},
    }
    try:
        import yaml, os
        if os.path.exists(path):
            with open(path) as f:
                cfg = yaml.safe_load(f)
            return cfg
    except Exception:
        pass
    return defaults


CONFIG = load_config()
ROUTER_MODEL = CONFIG["router"]["model"]
ROUTES = CONFIG["routes"]
PRICE = CONFIG["pricing"]

# ---- Schemas (JSON Schema for output_config.format) ------------------------
ROUTER_SCHEMA = {
    "type": "object",
    "properties": {
        "tier": {"type": "string", "enum": ["simple", "hard"]},
        "reason": {"type": "string"},
    },
    "required": ["tier", "reason"],
    "additionalProperties": False,
}
ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
    },
    "required": ["answer", "confidence"],
    "additionalProperties": False,
}

ROUTER_SYSTEM = (
    "You are a task-difficulty router. Label each task 'simple' if it is a "
    "classification, extraction, or single-step lookup a small model handles well. "
    "Label it 'hard' if it needs multi-step arithmetic, multi-hop logic, or careful "
    "reasoning where a small model is error-prone. Return tier + a one-line reason."
)
EXEC_SYSTEM = (
    "You are a precise task executor. Do exactly what the task asks. Think silently; "
    "put ONLY the final answer in the 'answer' field, as briefly as the task requests."
)


def _usage(u):
    return {"in": u.input_tokens, "out": u.output_tokens}


def call_structured(client, model, system, user, schema, max_tokens=512):
    """Native structured output via output_config.format. Returns (obj, usage)."""
    for attempt in range(5):
        try:
            r = client.messages.create(
                model=model, max_tokens=max_tokens, temperature=0, system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
            )
            text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
            obj = json.loads(text)  # guaranteed valid by constrained decoding
            return obj, _usage(r.usage), r.stop_reason
        except Exception as e:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)


def call_naive_json(client, model, system, user, max_tokens=512):
    """Naive: ask for JSON in the prompt only (no constraint). Returns (raw_text, usage)."""
    instr = (system + "\n\nReturn ONLY a JSON object of the form "
             '{"answer": "...", "confidence": "low|medium|high"}. No prose, no markdown.')
    for attempt in range(5):
        try:
            r = client.messages.create(
                model=model, max_tokens=max_tokens, temperature=0, system=instr,
                messages=[{"role": "user", "content": user}],
            )
            text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
            return text, _usage(r.usage)
        except Exception:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)


def cost(model, usage):
    p = PRICE[model]
    return (usage["in"] * p["in"] + usage["out"] * p["out"]) / 1_000_000


def grade(task, answer_text: str) -> bool:
    if getattr(task, "grader", None):
        try:
            return bool(task.grader(answer_text or ""))
        except Exception:
            return False
    a = (answer_text or "").lower()
    return any(e in a for e in task.answer)


def _schema_ok(obj):
    return (isinstance(obj, dict)
            and isinstance(obj.get("answer"), str)
            and obj.get("confidence") in ("low", "medium", "high"))


def parse_strict(text: str):
    """What a normal downstream consumer does: plain json.loads + schema check.
    Fences, preamble, trailing prose all cause failure here."""
    try:
        return _schema_ok(json.loads(text))
    except Exception:
        return False


def parse_lenient(text: str):
    """Best-effort recovery: pull the first {...} and parse it. Models a defensive
    consumer that tries to salvage malformed output."""
    if parse_strict(text):
        return True
    m = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not m:
        return False
    try:
        return _schema_ok(json.loads(m.group(0)))
    except Exception:
        return False


def try_parse_json(text: str):
    """Back-compat helper used by the native re-validation path (lenient)."""
    return parse_lenient(text), None


# ---------------------------------------------------------------------------
def exp_routing(client, tasks, verbose=False):
    """Route each task, plus all-Haiku and all-Sonnet baselines."""
    results = {"routed": [], "all_haiku": [], "all_sonnet": []}
    router_correct = 0
    routed_to = {"haiku": 0, "sonnet": 0}
    router_cost = 0.0

    for t in tasks:
        # --- router decision (config's router model, structured) ---
        dec, ru, _ = call_structured(client, ROUTER_MODEL, ROUTER_SYSTEM, t.prompt, ROUTER_SCHEMA, max_tokens=200)
        router_cost += cost(ROUTER_MODEL, ru)
        tier = dec["tier"]
        router_correct += (tier == t.truth_tier)
        chosen = ROUTES.get(tier, HAIKU)
        routed_to["sonnet" if chosen == SONNET else "haiku"] += 1

        # --- execute on each config ---
        for cfg, model in (("routed", chosen), ("all_haiku", HAIKU), ("all_sonnet", SONNET)):
            obj, u, stop = call_structured(client, model, EXEC_SYSTEM, t.prompt, ANSWER_SCHEMA)
            ok = grade(t, obj.get("answer", ""))
            c = cost(model, u)
            if cfg == "routed":
                c_total = c  # exec cost; router cost tracked separately
            results[cfg].append({"id": t.id, "tier_truth": t.truth_tier,
                                 "model": model, "correct": ok, "cost": c})
        if verbose:
            print(f"  {t.id} truth={t.truth_tier} routed={tier}->{chosen.split('-')[1]} ")

    def summarize(rows, add_router=False):
        n = len(rows)
        acc = sum(r["correct"] for r in rows) / n
        c = sum(r["cost"] for r in rows) + (router_cost if add_router else 0.0)
        return {"accuracy": round(acc, 4), "cost_usd": round(c, 6), "n": n}

    return {
        "router_accuracy": round(router_correct / len(tasks), 4),
        "router_cost_usd": round(router_cost, 6),
        "routed_distribution": routed_to,
        "routed": summarize(results["routed"], add_router=True),
        "all_haiku": summarize(results["all_haiku"]),
        "all_sonnet": summarize(results["all_sonnet"]),
        "detail": results,
    }


def exp_violations(client, tasks, model=HAIKU, verbose=False):
    """Naive JSON prompting vs native structured outputs: schema-violation rate.
    Naive is scored STRICT (plain json.loads — what real consumers do) and LENIENT
    (regex recovery). Native is guaranteed valid except max_tokens/refusal edges."""
    naive_strict_viol = naive_lenient_viol = native_viol = 0
    naive_rows, native_rows = [], []
    for t in tasks:
        # naive prompting
        raw, _ = call_naive_json(client, model, EXEC_SYSTEM, t.prompt)
        strict_ok = parse_strict(raw)
        lenient_ok = parse_lenient(raw)
        if not strict_ok:
            naive_strict_viol += 1
        if not lenient_ok:
            naive_lenient_viol += 1
        naive_rows.append({"id": t.id, "strict_valid": strict_ok,
                          "lenient_valid": lenient_ok, "raw_head": (raw or "")[:80]})
        # native structured
        obj2, _, stop = call_structured(client, model, EXEC_SYSTEM, t.prompt, ANSWER_SCHEMA)
        ok2 = _schema_ok(obj2) and stop != "refusal" and stop != "max_tokens"
        if not ok2:
            native_viol += 1
        native_rows.append({"id": t.id, "valid": _schema_ok(obj2), "stop": stop})
        if verbose:
            print(f"  {t.id} naive_strict={strict_ok} naive_lenient={lenient_ok} native={ok2}")
    n = len(tasks)
    return {
        "model": model, "n": n,
        "naive_strict_violation_rate": round(naive_strict_viol / n, 4),
        "naive_lenient_violation_rate": round(naive_lenient_viol / n, 4),
        "native_violation_rate": round(native_viol / n, 4),
        "naive_strict_violations": naive_strict_viol,
        "naive_lenient_violations": naive_lenient_viol,
        "native_violations": native_viol,
        "naive_detail": naive_rows, "native_detail": native_rows,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", choices=["routing", "violations", "all"], default="all")
    ap.add_argument("--dataset", default="capability_gap",
                    help="which dataset to run: capability_gap | mixed_v1")
    ap.add_argument("--viol-model", default=HAIKU)
    ap.add_argument("--out", default="results.json")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    try:
        from anthropic import Anthropic
    except ImportError:
        sys.exit("pip install anthropic")
    import os
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY")
    client = Anthropic()

    tasks = get_dataset(args.dataset)
    print(f"dataset: {args.dataset}  (n={len(tasks)}, "
          f"{sum(1 for t in tasks if t.truth_tier=='hard')} hard)")
    out = {"config": {"haiku": HAIKU, "sonnet": SONNET, "pricing": PRICE,
                      "dataset": args.dataset, "n_tasks": len(tasks)}}

    if args.exp in ("routing", "all"):
        print("=== A) ROUTING ===")
        r = exp_routing(client, tasks, args.verbose)
        out["routing"] = r
        print(f"  router accuracy: {r['router_accuracy']*100:.0f}%  "
              f"distribution: {r['routed_distribution']}")
        print(f"  {'config':>11} | {'acc':>5} | {'cost':>9}")
        for cfg in ("all_haiku", "routed", "all_sonnet"):
            e = r[cfg]
            print(f"  {cfg:>11} | {e['accuracy']*100:4.0f}% | ${e['cost_usd']:.5f}")
        sv = 100 * (1 - r["routed"]["cost_usd"] / r["all_sonnet"]["cost_usd"])
        print(f"  routed vs all-Sonnet: {sv:.0f}% cheaper, "
              f"accuracy {r['routed']['accuracy']*100:.0f}% vs {r['all_sonnet']['accuracy']*100:.0f}%")

    if args.exp in ("violations", "all"):
        print("\n=== C) SCHEMA VIOLATIONS (naive vs native) ===")
        v = exp_violations(client, tasks, args.viol_model, args.verbose)
        out["violations"] = v
        print(f"  model {v['model']}")
        print(f"  naive JSON (strict parse) : {v['naive_strict_violations']}/{v['n']} "
              f"violations ({v['naive_strict_violation_rate']*100:.0f}%)")
        print(f"  naive JSON (lenient parse): {v['naive_lenient_violations']}/{v['n']} "
              f"violations ({v['naive_lenient_violation_rate']*100:.0f}%)")
        print(f"  native structured         : {v['native_violations']}/{v['n']} "
              f"violations ({v['native_violation_rate']*100:.0f}%)")

    with open(args.out, "w") as f:
        json.dump(out, f, indent=2)
    print(f"\nWrote {args.out}")


if __name__ == "__main__":
    main()
