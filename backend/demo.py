from datetime import date, timedelta


def leaf(key, name, weight, **kwargs):
    return dict(id=key, name=name, weight=str(weight), **kwargs)


def group(key, weight, children, **kwargs):
    return leaf(key, key.upper(), weight, children=children, **kwargs)


def courses():
    examples = [
        ("web", "Desenvolvimento Web", [
            group("ra1", .5, [leaf("teoria1", "Prova teórica · RA1", 1)]),
            group("ra2", .5, [leaf("teoria2", "Prova teórica · RA2", .7, recovery="best"),
                              leaf("trabalho", "Trabalho prático", .3)])], {"teoria1": 8.5}, 1),
        ("ciber", "Sistemas Ciberfísicos", [
            leaf("ra1", "RA1", .3), leaf("ra2", "RA2", .3), leaf("ra3", "RA3", .4)],
         {"ra1": 6.5, "ra2": 7.5}, None),
        ("logica", "Lógica Matemática", [
            group("ra1", .75, [leaf("prova1", "Prova 1", .3), leaf("prova2", "Prova 2", .7)],
                  bonus_limit=1), leaf("ra2", "RA2", .25)], {"prova1": 9}, None),
    ]
    from .engine import Rules, walk
    for key, name, children, grades, bonus in examples:
        rules = Rules.model_validate({"root": leaf("final", "Média final", 1,
                                     children=children, bonus_limit=bonus), "passing": 7})
        assignments = [
            dict(id=n.id, name=n.name, maximum=10, grade=grades.get(n.id),
                 due=None if n.id in grades else (date.today() + timedelta(days=i + 2)).isoformat())
            for i, n in enumerate(walk(rules.root)) if not n.children
        ]
        yield "demo:" + key, name, assignments, rules.model_dump(mode="json")
