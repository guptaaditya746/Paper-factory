from types import SimpleNamespace

import pytest

from paperfactory.kgbench import generate


@pytest.fixture(autouse=True)
def _fake_release_audit(monkeypatch):
    """Generator tests use tiny fake ledgers that the real audit rejects; the release gate itself is tested in
    test_integrity.py, which puts the real audit module back."""
    monkeypatch.setattr(generate, "audit_", SimpleNamespace(audit=lambda run: {"checks": []}))
