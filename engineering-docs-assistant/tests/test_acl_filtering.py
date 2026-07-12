from assistant.indexes import IndexStore
from assistant.models import RetrievalFilters
from assistant.retriever import Retriever


def test_acl_excludes_unauthorized_docs(index_dir):
    store = IndexStore(index_dir)
    retriever = Retriever(store)

    # "backend" is on api_reference's ACL but not on rollback_runbook's or
    # incident_postmortem's, even though all three share service=checkout-api.
    filters = RetrievalFilters(service="checkout-api", groups=["backend"])
    authorized = retriever.authorized_chunks(filters)

    assert authorized, "expected at least one authorized chunk"
    doc_ids = {c.doc_id for c in authorized}
    assert doc_ids == {"api_reference"}
    assert "rollback_runbook" not in doc_ids
    assert "incident_postmortem" not in doc_ids


def test_no_groups_means_no_access(index_dir):
    store = IndexStore(index_dir)
    retriever = Retriever(store)

    filters = RetrievalFilters(service="checkout-api", groups=[])
    assert retriever.authorized_chunks(filters) == []


def test_retrieval_never_surfaces_unauthorized_chunks(index_dir):
    store = IndexStore(index_dir)
    retriever = Retriever(store)

    filters = RetrievalFilters(service="checkout-api", groups=["backend"])
    results = retriever.retrieve(
        "What was the root cause of the checkout-api incident?",
        filters,
        mode="hybrid",
    )

    assert all(sc.chunk.doc_id != "incident_postmortem" for sc in results)
    assert all(sc.chunk.doc_id != "rollback_runbook" for sc in results)
