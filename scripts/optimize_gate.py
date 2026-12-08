"""Module 7 answerability-gate optimization, in two phases.

  select  Choices on the gate dev set only. Each variant (feature options + features) is trained like the
          Module 4 model: grouped, stratified 5-fold CV on the train split picks the model family and
          hyperparameters, then a refit on all train rows. Variants are scored on the gate dev set; the best
          one (most correct, without letting more unanswerable questions through than the deployed gate)
          gets a threshold chosen on the gate dev set too. Writes the frozen candidate model and
          docs/results/module7_gate_selection.json. Test and held-out rows are not read.
  final   Run once, after `select`: deployed vs candidate gate on the test split (180 questions) and the
          human held-out set (30), exact McNemar on per-question correctness. Ships the candidate (copies it
          over models/answerability.joblib) only if it is better on the gate dev set and not worse on test
          or held-out accuracy. Writes docs/results/module7_gate_final.json.

Usage:
    python scripts/optimize_gate.py select
    python scripts/optimize_gate.py final [--ship]
"""
import argparse
import json
from dataclasses import replace
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_features import SOURCE_SETS, dataset_inputs  # noqa: E402
from compare_modes import mcnemar_exact  # noqa: E402
from datacopilot.pipeline.answerability import (  # noqa: E402
    DEPLOYED_FEATURES, MODEL_PATH, PARAM_GRIDS, bundle_options, cv_groups, fit_best, load_model, save_model, search,
)
from datacopilot.pipeline.features import FeatureOptions, extract_features  # noqa: E402
from datacopilot.pipeline.value_lookup import build_index  # noqa: E402
from datacopilot.questions import DATASETS, connect, load_gate_dev, load_heldout, load_question_set  # noqa: E402

CANDIDATE_PATH = ROOT / "models" / "answerability_candidate.joblib"
SELECTION_PATH = ROOT / "docs" / "results" / "module7_gate_selection.json"
FINAL_PATH = ROOT / "docs" / "results" / "module7_gate_final.json"
THRESHOLDS = tuple(round(t, 2) for t in np.arange(0.30, 0.71, 0.05))

# name -> (feature options, features added to the deployed 23). Listed simplest first (ties keep order).
VARIANTS = {
    "baseline (retrained)": (FeatureOptions(), ()),
    "metric words": (FeatureOptions(metric_words=True), ("n_metric_words",)),
    "codes removed": (FeatureOptions(code_tokens=True), ("n_codes",)),
    "fuzzy 0.80": (FeatureOptions(fuzzy_cutoff=0.80), ()),
    "hyphens split": (FeatureOptions(split_hyphens=True), ()),
    "name lookup": (FeatureOptions(), ("n_name_words",)),
    "metric + codes": (FeatureOptions(metric_words=True, code_tokens=True), ("n_metric_words", "n_codes")),
    "all four": (FeatureOptions(metric_words=True, code_tokens=True, split_hyphens=True, fuzzy_cutoff=0.80),
                 ("n_metric_words", "n_codes")),
    "all four + name lookup": (FeatureOptions(metric_words=True, code_tokens=True, split_hyphens=True,
                                              fuzzy_cutoff=0.80), ("n_metric_words", "n_codes", "n_name_words")),
}


def with_lookup(inputs: dict) -> dict:
    """Same (schema, context) per dataset, with the name-lookup index attached to the context."""
    out = {}
    for ds, (schema, context) in inputs.items():
        conn = connect(ds)
        out[ds] = (schema, replace(context, value_index=build_index(conn, ds, schema)))
    return out


def train_questions(split: str = "train") -> list[dict]:
    """Rows of the four Module 3 sets with the given split (only "train" is read in the select phase)."""
    return [{**q, "question_set": name} for name in SOURCE_SETS for q in load_question_set(name)
            if q["split"] == split]


def feature_frame(questions: list[dict], inputs: dict, options: FeatureOptions) -> pd.DataFrame:
    """id, metadata and all features for each question, computed with `options`."""
    rows = []
    for q in questions:
        schema, context = inputs[q["dataset"]]
        rows.append({"id": q["id"], "dataset": q["dataset"], "answerable": int(q["answerable"]),
                     "purpose": q.get("purpose") or ("answerable" if q["answerable"] else q["unanswerable_type"]),
                     **extract_features(q["question"], schema, context, options)})
    return pd.DataFrame(rows)


def gate_metrics(y_true, prob, threshold: float, groups=None) -> dict:
    """Correct / false refusals (answerable refused) / false accepts (unanswerable let through)."""
    y, p = np.asarray(y_true).astype(int), np.asarray(prob, dtype=float)
    pred = (p >= threshold).astype(int)
    correct = pred == y
    out = {"n": int(len(y)), "correct": int(correct.sum()), "accuracy": round(float(correct.mean()), 4),
           "false_refusals": int(((y == 1) & (pred == 0)).sum()), "false_accepts": int(((y == 0) & (pred == 1)).sum()),
           "answerable": int((y == 1).sum()), "unanswerable": int((y == 0).sum())}
    if groups is not None:
        g = pd.Series(correct, index=range(len(y))).groupby(np.asarray(groups))
        out["by_group"] = {k: f"{int(v.sum())}/{len(v)}" for k, v in g}
    return out


def pick_variant(scores: dict[str, dict], max_false_accepts: int) -> str:
    """Most correct variant whose false accepts do not exceed `max_false_accepts` (first listed wins ties)."""
    allowed = [n for n, s in scores.items() if s["false_accepts"] <= max_false_accepts]
    if not allowed:
        raise ValueError("no variant keeps false accepts within the limit")
    return max(allowed, key=lambda n: (scores[n]["correct"], -list(scores).index(n)))


def pick_threshold(y_true, prob, max_false_accepts: int, thresholds=THRESHOLDS) -> float:
    """Threshold with the most correct answers and false accepts within the limit (closest to 0.5 on ties)."""
    best = None
    for t in thresholds:
        m = gate_metrics(y_true, prob, t)
        if m["false_accepts"] > max_false_accepts:
            continue
        key = (m["correct"], -abs(t - 0.5))
        if best is None or key > best[0]:
            best = (key, t)
    if best is None:
        raise ValueError("no threshold keeps false accepts within the limit")
    return best[1]


def train_variant(train: pd.DataFrame, features: list[str], grids: dict | None = None, n_folds: int = 5):
    """Module 4 procedure: grouped CV search on train rows, refit the best configuration."""
    results = search(train[features], train.answerable, cv_groups(train.id), grids or PARAM_GRIDS, n_folds)
    return fit_best(train[features], train.answerable, results[0]), results[0]


def probabilities(bundle: dict, questions: list[dict], inputs: dict) -> np.ndarray:
    """P(answerable) from a saved bundle, with the bundle's own feature options."""
    frame = feature_frame(questions, inputs, bundle_options(bundle))
    return bundle["model"].predict_proba(frame[bundle["feature_names"]])[:, 1]


def select(inputs: dict, grids: dict | None = None, n_folds: int = 5, candidate_path: Path = CANDIDATE_PATH,
           deployed: dict | None = None) -> dict:
    """Phase 1 (gate dev only). Returns the selection record; saves the candidate bundle."""
    train_q, dev_q = train_questions("train"), load_gate_dev()
    deployed = deployed or load_model()
    dev_y = [int(q["answerable"]) for q in dev_q]
    groups = [q["purpose"] for q in dev_q]
    p_dep = probabilities(deployed, dev_q, inputs)
    record = {"deployed": gate_metrics(dev_y, p_dep, deployed["threshold"], groups), "variants": {}}
    limit = record["deployed"]["false_accepts"]
    fitted = {}
    for name, (options, extra) in VARIANTS.items():
        train = feature_frame(train_q, inputs, options)
        features = list(DEPLOYED_FEATURES) + list(extra)
        model, best = train_variant(train, features, grids, n_folds)
        p = model.predict_proba(feature_frame(dev_q, inputs, options)[features])[:, 1]
        fitted[name] = (model, best, options, features, p)
        record["variants"][name] = {**gate_metrics(dev_y, p, 0.5, groups), "model": best.model,
                                    "params": best.params, "cv_macro_f1": round(best.mean, 4)}
        print(f"{name:22} {best.model:13} CV {best.mean:.3f} | dev {record['variants'][name]['correct']}/{len(dev_y)} "
              f"FR {record['variants'][name]['false_refusals']} FA {record['variants'][name]['false_accepts']}")
    chosen = pick_variant(record["variants"], limit)
    model, best, options, features, p = fitted[chosen]
    threshold = pick_threshold(dev_y, p, limit)
    record.update(chosen=chosen, threshold=threshold, max_false_accepts=limit,
                  threshold_sweep={str(t): gate_metrics(dev_y, p, t) for t in THRESHOLDS},
                  candidate_dev=gate_metrics(dev_y, p, threshold, groups))
    save_model(model, features, {"name": best.model, "params": best.params, "cv_macro_f1": round(best.mean, 4),
                                 "n_train": len(train_q), "variant": chosen},
               candidate_path, options=options, threshold=threshold)
    return record


def final(inputs: dict, deployed: dict, candidate: dict) -> dict:
    """Phase 2 (once): deployed vs candidate on the test split and the held-out set."""
    sets = {"test": train_questions("test"), "heldout": load_heldout()}
    out = {}
    for name, questions in sets.items():
        y = np.array([int(q["answerable"]) for q in questions])
        groups = [("answerable" if q["answerable"] else q["unanswerable_type"]) for q in questions]
        pd_, pc = probabilities(deployed, questions, inputs), probabilities(candidate, questions, inputs)
        right_d = (pd_ >= deployed["threshold"]).astype(int) == y
        right_c = (pc >= candidate["threshold"]).astype(int) == y
        mc = mcnemar_exact(pd.Series(right_c), pd.Series(right_d))
        changed = [{"id": q["id"], "answerable": bool(q["answerable"]), "p_deployed": round(float(a), 3),
                    "p_candidate": round(float(b), 3), "right_deployed": bool(rd), "right_candidate": bool(rc)}
                   for q, a, b, rd, rc in zip(questions, pd_, pc, right_d, right_c) if rd != rc]
        out[name] = {"deployed": gate_metrics(y, pd_, deployed["threshold"], groups),
                     "candidate": gate_metrics(y, pc, candidate["threshold"], groups),
                     "mcnemar": {"only_candidate": mc["only_validated"], "only_deployed": mc["only_baseline"],
                                 "discordant": mc["discordant"], "p_value": round(mc["p_value"], 4)},
                     "changed": changed}
    return out


def ship_decision(selection: dict, final_result: dict) -> tuple[bool, str]:
    """Ship only if better on gate dev and not worse on test or held-out accuracy."""
    dev_better = selection["candidate_dev"]["correct"] > selection["deployed"]["correct"]
    worse = [s for s, r in final_result.items() if r["candidate"]["correct"] < r["deployed"]["correct"]]
    if not dev_better:
        return False, "not better on the gate dev set"
    if worse:
        return False, f"worse on {', '.join(worse)}"
    return True, "better on the gate dev set and not worse on test or held-out"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Module 7 gate optimization.")
    parser.add_argument("phase", choices=("select", "final"))
    parser.add_argument("--ship", action="store_true", help="final: copy the candidate over the deployed model if it qualifies")
    args = parser.parse_args(argv)
    inputs = with_lookup({ds: dataset_inputs(ds) for ds in DATASETS})
    if args.phase == "select":
        record = select(inputs)
        SELECTION_PATH.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
        print(f"chosen: {record['chosen']} at threshold {record['threshold']}: dev {record['candidate_dev']['correct']}"
              f"/{record['candidate_dev']['n']} (deployed {record['deployed']['correct']}); saved {CANDIDATE_PATH}")
        return 0
    if FINAL_PATH.exists():
        print(f"{FINAL_PATH} exists: the final measurement is run once only.")
        return 1
    selection = json.loads(SELECTION_PATH.read_text())
    deployed, candidate = load_model(MODEL_PATH), load_model(CANDIDATE_PATH)
    result = final(inputs, deployed, candidate)
    ship, reason = ship_decision(selection, result)
    FINAL_PATH.write_text(json.dumps({"ship": ship, "reason": reason, **result}, indent=1) + "\n", encoding="utf-8")
    for name, r in result.items():
        print(f"{name:8} deployed {r['deployed']['correct']}/{r['deployed']['n']} candidate {r['candidate']['correct']}"
              f"/{r['candidate']['n']} McNemar p {r['mcnemar']['p_value']}")
    print(f"ship: {ship} ({reason})")
    if ship and args.ship:
        shutil.copyfile(MODEL_PATH, MODEL_PATH.with_name("answerability_module4.joblib"))
        shutil.copyfile(CANDIDATE_PATH, MODEL_PATH)
        print(f"shipped: {CANDIDATE_PATH.name} -> {MODEL_PATH.name} (old model kept as answerability_module4.joblib)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
