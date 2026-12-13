from agentflorence.core.usage import Total, UsageLine, input_total, sum_known, total_tokens


def line(**kw: object) -> UsageLine:
    base = {
        "model": "m",
        "input_tokens": 10,
        "cache_read_tokens": 3,
        "cache_write_tokens": 2,
        "output_tokens": 7,
        "reasoning_tokens": 4,
    }
    return UsageLine.model_validate({**base, **kw})


def test_total_is_disjoint_input_plus_output_which_already_holds_reasoning() -> None:
    assert total_tokens(line()) == 22
    assert input_total(line()) == 15


def test_total_is_unknown_when_any_part_is_unknown() -> None:
    for part in ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens"):
        assert total_tokens(line(**{part: None})) is None
    assert total_tokens(line(reasoning_tokens=None)) == 22


def test_sum_never_treats_unknown_as_zero() -> None:
    assert sum_known([1, 2]) == Total(value=3, incomplete=False)
    assert sum_known([1, None]) == Total(value=1, incomplete=True)
    assert sum_known([None, None]) == Total(value=None, incomplete=True)
    assert sum_known([]) == Total(value=0, incomplete=False)


def test_unreported_quantities_default_to_unknown() -> None:
    assert UsageLine(model="m").input_tokens is None
