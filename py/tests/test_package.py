import importlib

import pytest

import radar


def test_version() -> None:
    assert radar.__version__ == "0.1.0"


@pytest.mark.parametrize("name", ["enrich", "evals", "ml", "publish"])
def test_subpackages_import(name: str) -> None:
    mod = importlib.import_module(f"radar.{name}")
    assert mod.__doc__
