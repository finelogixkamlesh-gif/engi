from assistant import DATA_DOCS_DIR
from assistant.indexes import build_index

import pytest


@pytest.fixture(scope="session")
def index_dir(tmp_path_factory):
    """Build the index once per test session into an isolated temp dir."""
    path = tmp_path_factory.mktemp("local_index")
    build_index(DATA_DOCS_DIR, path)
    return path
