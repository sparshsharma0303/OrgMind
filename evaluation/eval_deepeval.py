import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_PATH = PROJECT_ROOT / "goldens" / "golden_dataset_retriever.json"
CACHE_PATH = PROJECT_ROOT / "evaluation" / "deepeval_cache.json"
RESULTS_PATH = PROJECT_ROOT / "evaluation" / "deepeval_results.json"

load_dotenv(PROJECT_ROOT / ".env")
os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "1"

from deepeval.metrics import (  # noqa: E402
    ContextualPrecisionMetric,
    ContextualRecallMetric,
)
from deepeval.test_case import LLMTestCase  # noqa: E402

from src.config import JUDGE_MODEL  # noqa: E402
from src.retrieval.retriever import retrieve_hybrid  # noqa: E402


def load_json(path, default):
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON in {path}: {exc}") from exc
    except OSError as exc:
        raise RuntimeError(f"Could not read {path}: {exc}") from exc


def save_json(path, value):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = path.with_suffix(path.suffix + ".tmp")
        with temporary_path.open("w", encoding="utf-8") as file:
            json.dump(value, file, indent=2, ensure_ascii=False)
            file.write("\n")
        temporary_path.replace(path)
    except OSError as exc:
        raise RuntimeError(f"Could not write {path}: {exc}") from exc


def load_dataset():
    if not DATASET_PATH.exists():
        raise RuntimeError(
            f"Dataset is missing: {DATASET_PATH}"
        )

    dataset = load_json(DATASET_PATH, None)
    if not isinstance(dataset, list):
        raise RuntimeError("Dataset must contain a JSON list")

    for position, entry in enumerate(dataset):
        if not isinstance(entry, dict):
            raise RuntimeError(
                f"Dataset entry at index {position} must be an object"
            )
        ideal_answer = entry.get("ideal_answer")
        if not isinstance(ideal_answer, str) or not ideal_answer.strip():
            entry_id = entry.get("id", position)
            raise RuntimeError(
                f"Dataset entry id {entry_id} has no ideal_answer"
            )

    return dataset


def cache_key(metric_name, question, ideal_answer, retrieval_context):
    payload = {
        "metric": metric_name,
        "judge_model": JUDGE_MODEL,
        "question": question,
        "ideal_answer": ideal_answer,
        "retrieval_context": retrieval_context,
    }
    encoded = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def mean(values):
    return sum(values) / len(values) if values else 0.0


def git_commit():
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(PROJECT_ROOT),
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return "unknown"


def evaluate(dataset, retrieve_fn, candidates=None):
    cache = load_json(CACHE_PATH, {})
    if not isinstance(cache, dict):
        raise RuntimeError(
            f"Cache must contain a JSON object: {CACHE_PATH}"
        )

    recall_scores = []
    precision_scores = []
    specific_recall = []
    specific_precision = []
    broad_recall = []
    broad_precision = []
    below_threshold_ids = []
    per_id_scores = {}
    total_evaluation_cost = 0.0

    for entry in dataset:
        entry_id = entry["id"]
        question = entry["question"]
        question_type = entry["type"]
        ideal_answer = entry["ideal_answer"]

        if candidates is None:
            results = retrieve_fn(question, top_k=5)
        else:
            results = retrieve_fn(question, top_k=5, candidates=candidates)
        retrieval_context = [
            (
                f"{result.get('doc_name') or ''}, "
                f"p. {result.get('page')}\n"
                f"{result.get('heading') or ''}\n"
                f"{result.get('text') or ''}"
            )
            for result in results
        ]

        test_case = LLMTestCase(
            input=question,
            actual_output="Output not generated yet",
            expected_output=ideal_answer,
            retrieval_context=retrieval_context,
        )

        metric_results = {}
        for metric_name, metric_factory in (
            (
                "ContextualRecallMetric",
                lambda: ContextualRecallMetric(
                    model=JUDGE_MODEL,
                    include_reason=True,
                    async_mode=False,
                    threshold=0.5,
                ),
            ),
            (
                "ContextualPrecisionMetric",
                lambda: ContextualPrecisionMetric(
                    model=JUDGE_MODEL,
                    include_reason=True,
                    async_mode=False,
                    threshold=0.5,
                ),
            ),
        ):
            key = cache_key(
                metric_name,
                question,
                ideal_answer,
                retrieval_context,
            )

            cached = cache.get(key)
            if isinstance(cached, dict):
                score = cached.get("score")
                reason = cached.get("reason")
                if isinstance(score, (int, float)) and isinstance(reason, str):
                    metric_results[metric_name] = {
                        "score": float(score),
                        "reason": reason,
                        "cost": 0.0,
                    }
                    continue

            metric = metric_factory()
            metric.measure(test_case)
            score = float(metric.score)
            reason = getattr(metric, "reason", "") or ""
            cost = getattr(metric, "evaluation_cost", 0.0)
            if not isinstance(cost, (int, float)):
                cost = 0.0
            cost = float(cost)

            metric_results[metric_name] = {
                "score": score,
                "reason": reason,
                "cost": cost,
            }
            cache[key] = {
                "score": score,
                "reason": reason,
                "evaluation_cost": cost,
            }
            save_json(CACHE_PATH, cache)

        recall = metric_results["ContextualRecallMetric"]["score"]
        precision = metric_results["ContextualPrecisionMetric"]["score"]
        recall_cost = metric_results["ContextualRecallMetric"]["cost"]
        precision_cost = metric_results["ContextualPrecisionMetric"]["cost"]
        total_evaluation_cost += recall_cost + precision_cost

        recall_scores.append(recall)
        precision_scores.append(precision)
        if question_type == "specific":
            specific_recall.append(recall)
            specific_precision.append(precision)
        elif question_type == "broad":
            broad_recall.append(recall)
            broad_precision.append(precision)

        per_id_scores[str(entry_id)] = {
            "recall": recall,
            "precision": precision,
        }
        if recall < 0.5 or precision < 0.5:
            below_threshold_ids.append(entry_id)

    output = {
        "mean_recall": mean(recall_scores),
        "mean_precision": mean(precision_scores),
        "specific": {
            "mean_recall": mean(specific_recall),
            "mean_precision": mean(specific_precision),
        },
        "broad": {
            "mean_recall": mean(broad_recall),
            "mean_precision": mean(broad_precision),
        },
        "below_threshold_ids": below_threshold_ids,
        "per_id_scores": per_id_scores,
        "total_evaluation_cost": total_evaluation_cost,
    }
    return output


def print_output(output):
    print(f"Mean recall: {output['mean_recall']:.4f}")
    print(f"Mean precision: {output['mean_precision']:.4f}")
    print(
        "Specific - "
        f"mean recall: {output['specific']['mean_recall']:.4f}, "
        f"mean precision: {output['specific']['mean_precision']:.4f}"
    )
    print(
        "Broad - "
        f"mean recall: {output['broad']['mean_recall']:.4f}, "
        f"mean precision: {output['broad']['mean_precision']:.4f}"
    )
    print(f"IDs below 0.5: {output['below_threshold_ids']}")
    print(
        f"Total metric evaluation cost: "
        f"${output['total_evaluation_cost']:.6f}"
    )


def print_cached_failures(dataset, retrieve_fn, candidates=None):
    cache = load_json(CACHE_PATH, {})
    if not isinstance(cache, dict):
        raise RuntimeError(
            f"Cache must contain a JSON object: {CACHE_PATH}"
        )

    found = False
    for entry in dataset:
        entry_id = entry["id"]
        question = entry["question"]
        ideal_answer = entry["ideal_answer"]

        if candidates is None:
            results = retrieve_fn(question, top_k=5)
        else:
            results = retrieve_fn(question, top_k=5, candidates=candidates)
        retrieval_context = [
            (
                f"{result.get('doc_name') or ''}, "
                f"p. {result.get('page')}\n"
                f"{result.get('heading') or ''}\n"
                f"{result.get('text') or ''}"
            )
            for result in results
        ]

        metric_entries = {}
        for metric_name in (
            "ContextualRecallMetric",
            "ContextualPrecisionMetric",
        ):
            key = cache_key(
                metric_name,
                question,
                ideal_answer,
                retrieval_context,
            )
            cached = cache.get(key)
            if not isinstance(cached, dict):
                metric_entries[metric_name] = None
                continue
            score = cached.get("score")
            reason = cached.get("reason")
            if not isinstance(score, (int, float)):
                metric_entries[metric_name] = None
                continue
            if not isinstance(reason, str):
                reason = ""
            metric_entries[metric_name] = {
                "score": float(score),
                "reason": reason,
            }

        recall_entry = metric_entries["ContextualRecallMetric"]
        precision_entry = metric_entries["ContextualPrecisionMetric"]
        if recall_entry is None or precision_entry is None:
            continue

        recall = recall_entry["score"]
        precision = precision_entry["score"]
        if recall >= 0.5 and precision >= 0.5:
            continue

        found = True
        print(f"\nID: {entry_id}")
        print(f"Question: {question}")
        print(f"Ideal answer: {ideal_answer}")

        print("Expected:")
        for expected in entry["expected"]:
            print(
                f"- {expected['doc_name']}, "
                f"p. {expected['page']}"
            )

        print(f"Recall: {recall:.4f}")
        print(f"Recall reason: {recall_entry['reason']}")
        print(f"Precision: {precision:.4f}")
        print(f"Precision reason: {precision_entry['reason']}")

        print("Retrieved rank order:")
        for rank, result in enumerate(results, start=1):
            print(
                f"{rank}. {result.get('doc_name') or ''}, "
                f"p. {result.get('page')}"
            )

    if not found:
        print("No cached failures below 0.5.")


def append_result(
    output,
    description,
    retriever_name,
    reranker_model,
    candidates,
):
    existing = load_json(RESULTS_PATH, [])
    if not isinstance(existing, list):
        raise RuntimeError(
            f"Results file must contain a JSON list: {RESULTS_PATH}"
        )

    existing.append({
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "description": description,
        "git_commit": git_commit(),
        "judge_model": JUDGE_MODEL,
        "retriever": retriever_name,
        "reranker_model": reranker_model,
        "candidates": candidates,
        "mean_recall": output["mean_recall"],
        "mean_precision": output["mean_precision"],
        "specific": output["specific"],
        "broad": output["broad"],
        "per_id_scores": output["per_id_scores"],
        "below_threshold_ids": output["below_threshold_ids"],
    })
    save_json(RESULTS_PATH, existing)


def main():
    parser = argparse.ArgumentParser(
        description="Run DeepEval LLM-as-a-judge retrieval evaluation"
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--description",
        default="retrieval hybrid",
        help="Description for a saved full-run result",
    )
    parser.add_argument(
        "--show-failures",
        action="store_true",
        help="Print cached failures below 0.5 without calling the judge",
    )
    parser.add_argument(
        "--retriever",
        choices=["hybrid", "pages"],
        default="hybrid",
        help="Retriever to evaluate",
    )
    parser.add_argument(
        "--reranker",
        default=None,
        help="CrossEncoder reranker model to use for this run",
    )
    parser.add_argument(
        "--candidates",
        type=int,
        default=20,
        help="Number of fused candidates to rerank (default: 20)",
    )
    args = parser.parse_args()

    try:
        if args.limit is not None and args.limit < 0:
            raise RuntimeError("--limit must be zero or greater")
        if args.candidates < 1:
            raise RuntimeError("--candidates must be one or greater")

        dataset = load_dataset()
        selected = dataset if args.limit is None else dataset[:args.limit]
        if not selected:
            raise RuntimeError("No dataset entries to evaluate")

        from src.config import RERANKER_MODEL
        from src.retrieval import reranker as reranker_module

        reranker_model = args.reranker or RERANKER_MODEL
        reranker_module.RERANKER_MODEL = reranker_model
        reranker_module._reranker_model = None

        if args.retriever == "pages":
            from src.retrieval.retriever import retrieve_pages

            retrieve_fn = retrieve_pages
        else:
            from src.retrieval.retriever import retrieve_hybrid

            retrieve_fn = retrieve_hybrid

        if args.show_failures:
            print_cached_failures(
                selected,
                retrieve_fn,
                candidates=args.candidates,
            )
        else:
            output = evaluate(
                selected,
                retrieve_fn,
                candidates=args.candidates,
            )
            print_output(output)

        if args.limit is None and not args.show_failures:
            append_result(
                output,
                args.description,
                args.retriever,
                reranker_model,
                args.candidates,
            )
    except Exception as exc:
        print(f"DeepEval evaluation failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
