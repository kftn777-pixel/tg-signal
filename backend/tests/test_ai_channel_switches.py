"""Per-channel AI switches: model file size cap and lifetime. No LLM, no trades."""
from datetime import datetime, timedelta, timezone

from chmodel import _expired, _fit, _size


def test_fit_keeps_model_within_file_size():
    examples = [{"id": str(i), "text": "x" * 400, "comment": "y" * 100, "ai": {}} for i in range(40)]
    doc = _fit({"style": "s" * 3000, "examples": examples}, 8)
    assert _size(doc) <= 8 * 1024
    assert doc["examples"][-1]["id"] == "39"


def test_fit_keeps_style_when_it_fits():
    doc = _fit({"style": "short memo", "examples": []}, 64)
    assert doc == {"style": "short memo", "examples": []}


def test_expiry_uses_configured_lifetime():
    old = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    assert _expired(old, 3) is True
    assert _expired(old, 30) is False
