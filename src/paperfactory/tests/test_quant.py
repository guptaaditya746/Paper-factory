import random

import pytest

from paperfactory import quant


def test_pooled_refuses_rows_of_different_settings() -> None:
    eff = {"scale": "ratio", "decimals": 3}
    a = {"estimate": 0.8, "ci_low": 0.7, "ci_high": 0.9, "key": ["p99 latency", "ms", "16 cores"]}
    b = {"estimate": 0.9, "ci_low": 0.8, "ci_high": 1.0, "key": ["p99 latency", "ms", "16 cores"]}
    assert quant.pooled([a, b], eff)["studies"] == 2
    with pytest.raises(ValueError, match="different measures or settings"):
        quant.pooled([a, b | {"key": ["p99 latency", "ms", "64 cores"]}], eff)


def test_pooled_difference_scale() -> None:
    eff = {"scale": "difference", "decimals": 2}
    rows = [{"estimate": 1.0, "ci_low": 0.0, "ci_high": 2.0}, {"estimate": 3.0, "ci_low": 2.0, "ci_high": 4.0}]
    out = quant.pooled(rows, eff)
    assert out["estimate"] == 2.0 and out["studies"] == 2 and out["i2"] > 0


def test_draw_stays_in_range_and_avoids_real_values() -> None:
    rng = random.Random(1)
    for _ in range(200):
        v = quant.draw(0.500, 0.502, 3, rng, forbidden=[0.501])
        assert v in (0.5, 0.502)
    with pytest.raises(ValueError):
        quant.draw(0.501, 0.501, 3, rng, forbidden=[0.501])


def test_number_text() -> None:
    assert quant.number_text(0.8, 3) == "0.800"
    assert quant.number_text(8841823, 0) == "8,841,823"
    assert quant.number_text(6980, 0) == "6980"
    assert quant.number_text(1683.0) == "1683"
    assert quant.number_text(0.25) == "0.25"
    assert quant.number_text("graded 0-3") == "graded 0-3"
