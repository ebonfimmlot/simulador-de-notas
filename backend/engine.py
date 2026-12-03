from decimal import Decimal, ROUND_HALF_UP, ROUND_DOWN, ROUND_UP
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Node(Schema):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    weight: Decimal = Field(default=Decimal(1), gt=0, le=1)
    maximum: Decimal = Field(default=Decimal(10), gt=0, le=10000)
    canvas_id: str | None = None
    children: list["Node"] = Field(default_factory=list)
    bonus_limit: Decimal | None = Field(default=None, ge=0)
    recovery: Literal["replace", "best", "average"] | None = None
    cap: Decimal | None = Field(default=None, ge=0)
    decimals: int | None = Field(default=None, ge=0, le=6)
    rounding: Literal["half_up", "down", "up"] | None = None

    @model_validator(mode="after")
    def weights(self):
        if self.children and sum(n.weight for n in self.children) != 1:
            raise ValueError(f"Os pesos em {self.name} devem somar 1.")
        if (self.decimals is None) != (self.rounding is None):
            raise ValueError("Informe o método e o número de casas de arredondamento.")
        if self.children and self.canvas_id:
            raise ValueError("Somente avaliações podem ser vinculadas ao Canvas.")
        return self


class Condition(Schema):
    text: str
    node: str | None = None
    minimum: Decimal | None = Field(default=None, ge=0)


class Evidence(Schema):
    rule: str
    location: str
    excerpt: str = Field(min_length=1)


class Rules(Schema):
    root: Node
    passing: Decimal | None = Field(default=None, ge=0)
    conditions: list[Condition] = Field(default_factory=list)
    pending: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def references(self):
        nodes = list(walk(self.root))
        ids = {n.id for n in nodes}
        if len(ids) != len(nodes):
            raise ValueError("Identificadores de regras devem ser únicos.")
        for condition in self.conditions:
            if (condition.node is None) != (condition.minimum is None):
                raise ValueError("Uma condição numérica exige avaliação e nota mínima.")
            if condition.node is not None and condition.node not in ids:
                raise ValueError("Condição aponta para uma avaliação inexistente.")
        return self


class Inputs(Schema):
    grades: dict[str, Decimal] = Field(default_factory=dict)
    bonuses: dict[str, Decimal] = Field(default_factory=dict)
    recoveries: dict[str, Decimal] = Field(default_factory=dict)


def walk(node):
    yield node
    for child in node.children:
        yield from walk(child)


ROUNDING = {"half_up": ROUND_HALF_UP, "down": ROUND_DOWN, "up": ROUND_UP}


def evaluate(node, inputs, fill=None):
    recovery = inputs.recoveries.get(node.id)
    if recovery is not None and node.recovery == "replace":
        total, coverage = recovery, Decimal(1)
    elif node.children:
        total = Decimal(0)
        coverage = Decimal(0)
        for child in node.children:
            value, known = evaluate(child, inputs, fill)
            total += (value or 0) / child.maximum * node.maximum * child.weight
            coverage += known * child.weight
    else:
        grade = inputs.grades.get(node.id, fill * node.maximum if fill is not None else None)
        total, coverage = (grade or Decimal(0)), Decimal(grade is not None)

    if not coverage:
        return None, coverage
    # For partial results, apply the node rules to its normalized known share.
    score = total / coverage + inputs.bonuses.get(node.id, 0)
    if recovery is not None:
        if node.recovery == "replace":
            score = recovery
        elif node.recovery == "best":
            score = max(score, recovery)
        elif node.recovery == "average":
            score = (score + recovery) / 2
    if node.cap is not None:
        score = min(score, node.cap)
    if node.rounding is not None:
        score = score.quantize(Decimal(1).scaleb(-node.decimals), rounding=ROUNDING[node.rounding])
    return score * coverage, coverage


def validate_inputs(rules, inputs):
    nodes = {n.id: n for n in walk(rules.root)}
    for values, kind in [(inputs.grades, "grade"), (inputs.bonuses, "bonus"),
                         (inputs.recoveries, "recovery")]:
        for key, value in values.items():
            node = nodes.get(key)
            if node is None:
                raise ValueError(f"Avaliação desconhecida: {key}")
            maximum = node.maximum
            if kind == "grade" and node.children:
                raise ValueError("Uma nota deve pertencer a uma avaliação.")
            if kind == "bonus":
                maximum = node.bonus_limit
            if kind == "recovery" and node.recovery is None:
                maximum = None
            if maximum is None or not 0 <= value <= maximum:
                raise ValueError(f"Valor inválido em {node.name}.")


def summary(rules, inputs):
    validate_inputs(rules, inputs)
    accumulated, coverage = evaluate(rules.root, inputs)
    projected = accumulated if coverage == 1 else None
    minimum = evaluate(rules.root, inputs, Decimal(0))[0]
    maximum = evaluate(rules.root, inputs, Decimal(1))[0]
    status = "Em aberto"
    if rules.passing is not None and maximum < rules.passing:
        status = "Média mínima fora do alcance nesta simulação"
    elif projected is not None and rules.passing is not None:
        if projected < rules.passing:
            status = "Abaixo da média mínima"
        else:
            nodes = {n.id: n for n in walk(rules.root)}
            unmet = [c.text for c in rules.conditions if c.node is not None
                     and evaluate(nodes[c.node], inputs)[0] < c.minimum]
            if unmet:
                status = "Condição não atingida: " + ", ".join(unmet)
            elif rules.pending or any(c.node is None for c in rules.conditions):
                status = "Média atingida; condições a verificar"
            else:
                status = "Aprovação projetada"
    return {"partial": accumulated / coverage if coverage else None,
            "projected": projected, "accumulated": accumulated, "min": minimum,
            "max": maximum, "status": status}


def reverse(rules, inputs, target, goal):
    node = next((n for n in walk(rules.root) if n.id == target and not n.children), None)
    if node is None or not goal.is_finite() or goal < 0:
        raise ValueError("Selecione uma avaliação e uma meta válida.")
    trial = inputs.model_copy(deep=True)

    def score(grade, fill=0):
        trial.grades[target] = grade
        return evaluate(rules.root, trial, Decimal(fill))[0]

    if score(node.maximum) < goal:
        return {"needed": None, "possible": score(node.maximum, 1) >= goal}
    # Find the first hundredth that reaches the goal, including fractional maxima.
    lo, hi = 0, int(node.maximum * 100)
    if score(Decimal(hi) / 100) < goal:
        return {"needed": node.maximum, "possible": True}
    while lo < hi:
        mid = (lo + hi) // 2
        if score(Decimal(mid) / 100) >= goal:
            hi = mid
        else:
            lo = mid + 1
    return {"needed": Decimal(lo) / 100, "possible": True}


def impacts(rules, inputs):
    result = {}
    trial = inputs.model_copy(deep=True)
    for node in walk(rules.root):
        if node.children:
            continue
        trial.grades[node.id] = node.maximum
        high = evaluate(rules.root, trial, Decimal(0))[0]
        trial.grades[node.id] = Decimal(0)
        low = evaluate(rules.root, trial, Decimal(0))[0]
        result[node.id] = high - low
        trial.grades = inputs.grades.copy()
    return result
