from sitetailor.benchmarks.instructions import INSTRUCTIONS, damage, table


def _page(**change):
    s = {k: {"key": k, "text": f"{k} words", "titleSize": 40, "light": 0.95} for k in ("hero", "about", "services")}
    return {"s": s, "order": list(s), "header": "Menu", "footer": "End", "axe": [], "errors": [], "h1Count": 1, "phone": {"overflow": False}} | change


def test_only_what_the_request_did_not_ask_for_counts_as_damage():
    before, after = _page(), _page()
    assert damage(before, after, set()) == []
    after["s"]["about"].update(text="other words", light=0.1)
    assert damage(before, after, {"about"}) == []
    assert damage(before, after, {"hero"}) == ["about: text changed", "about: background changed"]
    del after["s"]["services"]
    after |= {"order": ["about", "hero"], "axe": ["color-contrast"], "h1Count": 2, "phone": {"overflow": True}}
    assert damage(before, after, {"about"}) == ["services section is gone", "accessibility: color-contrast", "2 main headlines", "page is wider than a phone"]
    assert "section order changed" in damage(before, after, set())


def test_a_request_done_with_damage_is_not_a_clean_success():
    rows = [{"level": "words", "done": True, "damage": []}, {"level": "words", "done": True, "damage": ["x"]}, {"level": "layout", "done": False, "damage": []}]
    assert table(rows).splitlines()[2:] == ["| words | 2 | 2 | 1 |", "| layout | 1 | 0 | 0 |", "| all | 3 | 2 | 1 |"]
    assert len({r[1] for r in INSTRUCTIONS}) == len(INSTRUCTIONS) == 22
