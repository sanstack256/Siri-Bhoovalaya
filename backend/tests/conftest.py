"""Pytest shared fixtures for unit, integration, and adversarial tests."""

import os
import pytest


@pytest.fixture(scope="session")
def test_graph_name() -> str:
    return os.environ.get("FALKORDB_TEST_GRAPH_NAME", "siri_bhoovalaya_test")
