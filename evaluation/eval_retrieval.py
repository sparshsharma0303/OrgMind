import argparse
import json
import math
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
EVALUATION_DIR = PROJECT_ROOT / "evaluation"
DATASET_PATH = PROJECT_ROOT / "goldens" / "golden_dataset_retriever.json"
RESULTS_PATH = EVALUATION_DIR / "results.json"
SUMMARY_PATH = EVALUATION_DIR / "summary.md"
INDEX_DOCSTORE_PATH = PROJECT_ROOT / "storage" / "aiesec" / "docstore.json"


def _load_json(path):
    try:
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc
    except FileNotFoundError:
        raise ValueError(f"Required dataset is missing: {path}") from None
    except OSError as exc:
        raise ValueError(f"Could not read {path}: {exc}") from exc


def _get_index_references():
    if not INDEX_DOCSTORE_PATH.exists():
        raise ValueError(
            f"Index docstore is missing: {INDEX_DOCSTORE_PATH}. "
            "Build the index before running evaluation."
        )

    docstore = _load_json(INDEX_DOCSTORE_PATH)
    ref_doc_info = docstore.get("docstore/ref_doc_info")
    if not isinstance(ref_doc_info, dict):
        raise ValueError(
            f"Invalid index docstore: missing docstore/ref_doc_info in "
            f"{INDEX_DOCSTORE_PATH}"
        )

    document_names = set()
    references = set()
    for info in ref_doc_info.values():
        if not isinstance(info, dict):
            continue
        metadata = info.get("metadata")
        if not isinstance(metadata, dict):
            continue
        doc_name = metadata.get("doc_name")
        page = metadata.get("page")
        if isinstance(doc_name, str):
            document_names.add(doc_name)
        if isinstance(doc_name, str) and isinstance(page, int):
            references.add((doc_name, page))

    return document_names, references

def _validate_dataset():
    dataset = _load_json(DATASET_PATH)
    if not isinstance(dataset, list):
        raise ValueError("Invalid dataset: expected a JSON list")
    if not dataset:
        raise ValueError("Invalid dataset: the list cannot be empty")

    indexed_doc_names, indexed_references = _get_index_references()
    seen_ids = set()

    for position, entry in enumerate(dataset):
        location = f"dataset entry at index {position}"
        if not isinstance(entry, dict):
            raise ValueError(f"Invalid {location}: expected an object")

        entry_id = entry.get("id")
        if not isinstance(entry_id, int) or isinstance(entry_id, bool):
            raise ValueError(f"Invalid {location}: id must be an integer")
        if entry_id in seen_ids:
            raise ValueError(f"Invalid {location}: duplicate id {entry_id}")
        seen_ids.add(entry_id)

        question = entry.get("question")
        if not isinstance(question, str) or not question.strip():
            raise ValueError(
                f"Invalid {location} (id={entry_id}): "
                "question must be a non-empty string"
            )

        question_type = entry.get("type")
        if question_type not in ("specific", "broad"):
            raise ValueError(
                f"Invalid {location} (id={entry_id}): "
                "type must be 'specific' or 'broad'"
            )

        expected = entry.get("expected")
        if not isinstance(expected, list) or not expected:
            raise ValueError(
                f"Invalid {location} (id={entry_id}): "
                "expected must be a non-empty list"
            )

        for expected_position, reference in enumerate(expected):
            reference_location = (
                f"{location} (id={entry_id}), "
                f"expected entry at index {expected_position}"
            )
            if not isinstance(reference, dict):
                raise ValueError(
                    f"Invalid {reference_location}: expected an object"
                )

            doc_name = reference.get("doc_name")
            page = reference.get("page")
            if not isinstance(doc_name, str) or not doc_name.strip():
                raise ValueError(
                    f"Invalid {reference_location}: "
                    "doc_name must be a non-empty string"
                )
            if not isinstance(page, int) or isinstance(page, bool):
                raise ValueError(
                    f"Invalid {reference_location}: page must be an integer"
                )
            if doc_name not in indexed_doc_names:
                raise ValueError(
                    f"Invalid {reference_location}: doc_name "
                    f"{doc_name!r} is not in the index"
                )
            if (doc_name, page) not in indexed_references:
                raise ValueError(
                    f"Invalid {reference_location}: "
                    f"{doc_name!r} page {page} is not in the index"
                )

    return dataset


def evaluate(retrieve_fn, top_k=5, candidates=None):
    dataset = _validate_dataset()

    def retrieve(question):
        if candidates is None:
            return retrieve_fn(question, top_k=top_k)
        return retrieve_fn(question, top_k=top_k, candidates=candidates)

    # Warm the retriever and embedding/reranker caches before timing.
    retrieve(dataset[0]["question"])

    hit_at_1 = 0
    hit_at_5 = 0
    reciprocal_ranks = []
    missed_ids = []
    elapsed_times = []

    for entry in dataset:
        expected = {
            (reference["doc_name"], reference["page"])
            for reference in entry["expected"]
        }

        started_at = time.perf_counter()
        results = retrieve(entry["question"])
        elapsed_times.append(time.perf_counter() - started_at)

        matched_rank = None
        for rank, result in enumerate(results, start=1):
            if not isinstance(result, dict):
                continue
            result_reference = (result.get("doc_name"), result.get("page"))
            if result_reference in expected:
                matched_rank = rank
                break

        if matched_rank == 1:
            hit_at_1 += 1
        if matched_rank is not None and matched_rank <= 5:
            hit_at_5 += 1
            reciprocal_ranks.append(1.0 / matched_rank)
        else:
            reciprocal_ranks.append(0.0)
            missed_ids.append(entry["id"])

    question_count = len(dataset)
    sorted_times = sorted(elapsed_times)
    p95_index = max(
        0,
        math.ceil(0.95 * len(sorted_times)) - 1,
    )

    metrics = {
        "hit_at_1": hit_at_1 / question_count,
        "hit_at_5": hit_at_5 / question_count,
        "mrr": sum(reciprocal_ranks) / question_count,
        "avg_time": sum(elapsed_times) / question_count,
        "p95_time": sorted_times[p95_index],
        "missed_ids": missed_ids,
        "num_questions": question_count,
    }

    print(f"Hit@1: {metrics['hit_at_1']:.4f}")
    print(f"Hit@5: {metrics['hit_at_5']:.4f}")
    print(f"MRR: {metrics['mrr']:.4f}")
    print(f"Average time per question: {metrics['avg_time']:.4f} seconds")
    print(f"P95 time per question: {metrics['p95_time']:.4f} seconds")
    print(f"Missed question IDs: {metrics['missed_ids']}")

    return metrics


def _git_commit():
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


def _escape_markdown(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def _rebuild_summary():
    if RESULTS_PATH.exists():
        runs = _load_json(RESULTS_PATH)
        if not isinstance(runs, list):
            raise ValueError(
                f"Invalid results file: expected a JSON list in {RESULTS_PATH}"
            )
    else:
        runs = []

    columns = [
        "Date",
        "Description",
        "Git Commit",
        "Questions",
        "Candidates",
        "Hit@1",
        "Hit@5",
        "MRR",
        "Avg Time (s)",
        "P95 Time (s)",
        "Missed IDs",
    ]
    lines = [
        "# Retrieval Evaluation Summary",
        "",
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join(["---"] * len(columns)) + " |",
    ]

    for run in runs:
        metrics = run.get("metrics", {})
        row = [
            run.get("date", ""),
            run.get("description", ""),
            run.get("git_commit", ""),
            run.get("num_questions", metrics.get("num_questions", "")),
            run.get("candidates", ""),
            metrics.get("hit_at_1", ""),
            metrics.get("hit_at_5", ""),
            metrics.get("mrr", ""),
            metrics.get("avg_time", ""),
            metrics.get("p95_time", ""),
            metrics.get("missed_ids", []),
        ]
        formatted_row = []
        for column, value in zip(columns, row):
            if column in ("Hit@1", "Hit@5", "MRR"):
                value = f"{float(value):.4f}" if value != "" else ""
            elif column in ("Avg Time (s)", "P95 Time (s)"):
                value = f"{float(value):.4f}" if value != "" else ""
            elif column == "Missed IDs":
                value = json.dumps(value)
            formatted_row.append(_escape_markdown(value))
        lines.append("| " + " | ".join(formatted_row) + " |")

    SUMMARY_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def save_result(metrics, description, reranker_model, candidates):
    if not isinstance(metrics, dict):
        raise ValueError("Invalid metrics: expected a dictionary")

    if RESULTS_PATH.exists():
        runs = _load_json(RESULTS_PATH)
        if not isinstance(runs, list):
            raise ValueError(
                f"Invalid results file: expected a JSON list in {RESULTS_PATH}"
            )
    else:
        runs = []

    run = {
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "description": description,
        "git_commit": _git_commit(),
        "num_questions": metrics["num_questions"],
        "reranker_model": reranker_model,
        "candidates": candidates,
        "metrics": metrics,
    }
    runs.append(run)

    RESULTS_PATH.write_text(
        json.dumps(runs, indent=2) + "\n",
        encoding="utf-8",
    )
    _rebuild_summary()


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate retrieval against the golden dataset"
    )
    parser.add_argument(
        "--retriever",
        choices=["baseline", "reranked", "hybrid", "pages"],
        default="baseline",
        help="Retriever to evaluate",
    )
    parser.add_argument(
        "--description",
        default=None,
        help="Description to store in the evaluation results",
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
        if args.candidates < 1:
            raise ValueError("--candidates must be one or greater")

        from src.config import RERANKER_MODEL
        from src.retrieval import reranker as reranker_module

        reranker_model = args.reranker or RERANKER_MODEL
        reranker_module.RERANKER_MODEL = reranker_model
        reranker_module._reranker_model = None

        if args.retriever == "reranked":
            from src.retrieval.retriever import retrieve_reranked

            retrieve_fn = retrieve_reranked
        elif args.retriever == "hybrid":
            from src.retrieval.retriever import retrieve_hybrid

            retrieve_fn = retrieve_hybrid
        elif args.retriever == "pages":
            from src.retrieval.retriever import retrieve_pages

            retrieve_fn = retrieve_pages
        else:
            from src.retrieval.retriever import retrieve

            retrieve_fn = retrieve

        description = args.description or args.retriever
        candidate_count = (
            args.candidates
            if args.retriever in ("reranked", "hybrid", "pages")
            else None
        )
        metrics = evaluate(
            retrieve_fn,
            top_k=5,
            candidates=candidate_count,
        )
        save_result(metrics, description, reranker_model, args.candidates)
    except Exception as exc:
        print(f"Evaluation failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
