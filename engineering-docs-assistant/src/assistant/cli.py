"""Command-line entrypoint: `python -m assistant.cli <command> ...`"""

from __future__ import annotations

import argparse
import sys

from . import DATA_DOCS_DIR, INDEX_DIR, OUTPUTS_DIR
from .corpus_map import render_corpus_map
from .evaluator import render_trace_report, run_full_eval
from .generator import generate
from .indexes import IndexStore, build_index
from .models import RetrievalFilters
from .reranker import Reranker
from .retriever import Retriever, VALID_MODES


def cmd_corpus_map(args: argparse.Namespace) -> int:
    print(render_corpus_map(DATA_DOCS_DIR))
    return 0


def cmd_index(args: argparse.Namespace) -> int:
    info = build_index(DATA_DOCS_DIR, INDEX_DIR)
    print(f"Indexed {info['num_docs']} documents into {info['num_chunks']} chunks.")
    print(f"Embedding backend: {info['embedding_backend']}")
    print(f"Index written to: {INDEX_DIR}")
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    store = IndexStore(INDEX_DIR)
    retriever = Retriever(store)
    reranker = Reranker()

    filters = RetrievalFilters(service=args.service, owner=args.owner, groups=args.group or [])
    retrieved = retriever.retrieve(args.question, filters, mode=args.mode, top_k=args.top_k)
    reranked = reranker.rerank(args.question, retrieved)
    answer = generate(args.question, reranked)

    print(f"Question: {args.question}")
    print(f"Filters: service={args.service} owner={args.owner} groups={args.group or []}")
    print(f"Mode: {args.mode}")
    print()
    print("Retrieved chunks (pre-rerank):")
    for sc in retrieved:
        print(f"  - {sc.chunk.chunk_id}  hybrid={sc.hybrid_score:.3f}")
    print()
    print("Rerank order:")
    for sc in reranked:
        print(f"  - {sc.chunk.chunk_id}  rerank={sc.rerank_score:.3f}")
    print()
    if answer.refused:
        print("REFUSED:", answer.answer)
        print("Missing evidence:", answer.missing_evidence)
    else:
        print(f"Answer ({answer.backend}):")
        print(answer.answer)
        print()
        print("Citations:", ", ".join(answer.citations))
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    result = run_full_eval(INDEX_DIR)

    for case in result["cases"]:
        status = "PASS" if case["passed"] else "FAIL"
        print(f"[{status}] {case['id']}: {case['question']}")
        print(f"  filters: {case['filters']}  mode: {case['mode']}")
        print(f"  retrieved: {case['retrieved_order']}")
        print(f"  rerank order: {case['rerank_order']}")
        if case["refused"]:
            print(f"  refused: {case['missing_evidence']}")
        else:
            print(f"  citations: {case['citations']}")
        print(f"  checks: {case['checks']}")
        print()

    tuning = result["tuning"]
    print("Tuning cycle (baseline vector-only vs tuned hybrid+rerank):")
    print(f"  question: {tuning['question']}")
    print(f"  baseline: {tuning['baseline']}")
    print(f"  tuned:    {tuning['tuned']}")
    print()

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    trace_path = OUTPUTS_DIR / "trace_report.md"
    trace_path.write_text(render_trace_report(result))
    print(f"Trace report written to: {trace_path}")

    print()
    print("ALL PASSED" if result["all_passed"] else "SOME CHECKS FAILED")
    return 0 if result["all_passed"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m assistant.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("corpus-map", help="Print a table of every document's metadata.")

    subparsers.add_parser("index", help="Build and persist the local vector/BM25 index.")

    ask_parser = subparsers.add_parser("ask", help="Ask a question against the indexed corpus.")
    ask_parser.add_argument("question")
    ask_parser.add_argument("--service", default=None)
    ask_parser.add_argument("--owner", default=None)
    ask_parser.add_argument(
        "--group", action="append", default=None, help="ACL group the caller belongs to (repeatable)."
    )
    ask_parser.add_argument("--mode", choices=VALID_MODES, default="hybrid")
    ask_parser.add_argument("--top-k", type=int, default=5)

    subparsers.add_parser("eval", help="Run the fixed evaluation suite and write the trace report.")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    handlers = {
        "corpus-map": cmd_corpus_map,
        "index": cmd_index,
        "ask": cmd_ask,
        "eval": cmd_eval,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
