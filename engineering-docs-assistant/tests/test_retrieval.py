from assistant.indexes import IndexStore
from assistant.models import RetrievalFilters
from assistant.retriever import Retriever


def test_hybrid_retrieval_finds_rollback_runbook(index_dir):
    store = IndexStore(index_dir)
    retriever = Retriever(store)
    filters = RetrievalFilters(service="checkout-api", groups=["sre"])

    results = retriever.retrieve(
        "How do we roll back checkout-api after a bad deploy?",
        filters,
        mode="hybrid",
        top_k=5,
    )

    assert results
    doc_ids = [sc.chunk.doc_id for sc in results[:3]]
    assert "rollback_runbook" in doc_ids


def test_all_modes_return_results_without_error(index_dir):
    store = IndexStore(index_dir)
    retriever = Retriever(store)
    filters = RetrievalFilters(service="checkout-api", groups=["sre"])

    for mode in ("vector", "keyword", "hybrid"):
        results = retriever.retrieve("rollback checkout-api deploy", filters, mode=mode)
        assert isinstance(results, list)
        assert results
