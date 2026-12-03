from decimal import Decimal

import pytest
from pydantic import ValidationError

from backend.demo import courses
from backend.engine import Inputs, Rules, impacts, reverse, summary


@pytest.fixture
def examples():
    return {key: Rules.model_validate(rules) for key, _, _, rules in courses()}


@pytest.mark.parametrize(("key", "grades", "bonuses", "expected"), [
    ("demo:web", {"teoria1": 8, "teoria2": 7, "trabalho": 9}, {"final": ".5"}, "8.3"),
    ("demo:ciber", {"ra1": 6, "ra2": 7, "ra3": 8}, {}, "7.1"),
    ("demo:logica", {"prova1": 5, "prova2": 7, "ra2": 8}, {"ra1": "1"}, "7.55"),
])
def test_demonstration_formulas(examples, key, grades, bonuses, expected):
    assert summary(examples[key], Inputs(grades=grades, bonuses=bonuses))["projected"] == Decimal(expected)


def test_missing_and_zero(examples):
    rules = examples["demo:ciber"]
    empty = summary(rules, Inputs())
    zero = summary(rules, Inputs(grades={"ra1": 0, "ra2": 8}))
    assert empty["partial"] is None and empty["accumulated"] is None
    assert zero["partial"] == 4
    assert zero["accumulated"] == Decimal("2.4")
    assert zero["projected"] is None
    assert zero["max"] == Decimal("6.4")


@pytest.mark.parametrize(("mode", "want"), [("best", "7.15"), ("replace", "6.45"), ("average", "6.8")])
def test_recovery(examples, mode, want):
    payload = examples["demo:web"].model_dump()
    payload["root"]["children"][1]["children"][0]["recovery"] = mode
    rules = Rules.model_validate(payload)
    result = summary(rules, Inputs(grades={"teoria1": 7, "teoria2": 7, "trabalho": 8}, recoveries={"teoria2": 5}))
    assert result["projected"] == Decimal(want)


def test_bonus_rounding_and_cap():
    rules = Rules.model_validate({
        "passing": 7, "root": {"id": "final", "name": "Final", "cap": 9.5, "decimals": 1,
                               "rounding": "half_up", "children": [
            {"id": "a", "name": "Avaliação", "bonus_limit": 2},
        ]},
    })
    assert summary(rules, Inputs(grades={"a": "6.44"}, bonuses={"a": ".51"}))["projected"] == 7
    assert summary(rules, Inputs(grades={"a": 9}, bonuses={"a": 2}))["projected"] == Decimal("9.5")
    with pytest.raises(ValueError):
        summary(rules, Inputs(grades={"a": 9}, bonuses={"a": 3}))


def test_reverse_and_impacts(examples):
    rules = examples["demo:web"]
    inputs = Inputs(grades={"teoria1": 8, "trabalho": 10})
    answer = reverse(rules, inputs, "teoria2", Decimal("7"))
    assert answer == {"needed": Decimal("4.29"), "possible": True}
    assert reverse(rules, inputs, "teoria2", Decimal("9.1"))["possible"] is False
    assert reverse(rules, Inputs(), "teoria2", Decimal("7")) == {"needed": None, "possible": True}
    assert impacts(rules, inputs)["teoria2"] == Decimal("3.5")
    assert "teoria2" not in inputs.grades


def test_invalid_weights(examples):
    payload = examples["demo:ciber"].model_dump()
    payload["root"]["children"][0]["weight"] = ".4"
    with pytest.raises(ValidationError, match="somar 1"):
        Rules.model_validate(payload)


def test_conditions(examples):
    payload = examples["demo:ciber"].model_dump()
    payload["conditions"] = [{"text": "Frequência"}, {"text": "RA1 mínimo", "node": "ra1", "minimum": 8}]
    rules = Rules.model_validate(payload)
    failed = summary(rules, Inputs(grades={"ra1": 7, "ra2": 9, "ra3": 9}))
    assert "RA1 mínimo" in failed["status"]
    unknown = summary(rules, Inputs(grades={"ra1": 8, "ra2": 9, "ra3": 9}))
    assert "condições a verificar" in unknown["status"]
