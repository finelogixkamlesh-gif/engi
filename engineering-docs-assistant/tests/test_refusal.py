from assistant.evaluator import run_full_eval
from assistant.generator import generate
from assistant.indexes import IndexStore
from assistant.models import RetrievalFilters
from assistant.reranker import Reranker
from assistant.retriever import Retriever


def _ask(index_dir, question, service=None, groups=None, mode="hybrid"):
    store = IndexStore(index_dir)
    retriever = Retriever(store)
    reranker = Reranker()
    filters = RetrievalFilters(service=service, groups=groups or [])
    retrieved = retriever.retrieve(question, filters, mode=mode)
    reranked = reranker.rerank(question, retrieved)
    return generate(question, reranked)


def test_refuses_on_unauthorized_access(index_dir):
    answer = _ask(
        index_dir,
        "What was the root cause of the checkout-api incident on 2026-06-17?",
        service="checkout-api",
        groups=["backend"],  # incident_postmortem requires sre/platform/security
    )
    assert answer.refused
    assert answer.citations == []
    assert answer.missing_evidence


def test_refuses_on_missing_evidence(index_dir):
    answer = _ask(
        index_dir,
        "What is the price of the annual enterprise support contract?",
        groups=["sre"],
    )
    assert answer.refused
    assert answer.citations == []
    assert answer.missing_evidence


def test_eval_command_runs_successfully(index_dir):
    result = run_full_eval(index_dir)
    assert len(result["cases"]) == 5
    assert result["all_passed"], result["cases"]
