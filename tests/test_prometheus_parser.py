"""Verifier regression tests, run separately from the submission score."""

import pytest

from test_outputs import _parse_prometheus


@pytest.mark.parametrize(
    "sample",
    [
        'tradewatch_requests_total{stage="wrong",status="ok",stage="payment"} 2',
        'tradewatch_stage_duration_ms_count{stage="payment",stage="payment"} 2',
        'tradewatch_stage_duration_ms_sum{stage = "wrong", stage="payment"} 5',
    ],
)
def test_duplicate_stage_rejected(sample):
    with pytest.raises(AssertionError, match="Duplicate label name: stage"):
        _parse_prometheus(sample)


def test_labels_are_scoped_to_one_sample():
    _, samples = _parse_prometheus(
        'metric{stage="payment",note="a,b"} 1\n'
        'metric{stage="inventory",note="c"} 2'
    )
    assert samples["metric"] == [
        ({"stage": "payment", "note": "a,b"}, 1),
        ({"stage": "inventory", "note": "c"}, 2),
    ]
