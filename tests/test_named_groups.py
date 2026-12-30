from datamate.parse.extract import _both_groups

GROUPS = ["Bánh mì", "Nước uống", "Khác"]


def test_both_named_groups_filter_a_spec_without_item_filters():
    s = {"type": "number", "measure": "revenue", "period": {"kind": "this_month"}}
    _both_groups(s, "tháng này bán được bao nhiêu tiền, tính cả bánh mì lẫn nước uống", GROUPS)
    assert s["where"] == [{"field": "item_group", "op": "in", "value": ["Bánh mì", "Nước uống"]}]


def test_no_change_without_two_groups_or_with_an_item_filter():
    s = {"type": "number", "measure": "revenue"}
    _both_groups(s, "tháng này bán được bao nhiêu tiền cả tháng", GROUPS)
    assert "where" not in s
    s = {"type": "number", "measure": "revenue", "where": [{"field": "item", "op": "eq", "value": "Bánh mì thịt"}]}
    _both_groups(s, "cả bánh mì lẫn nước uống", GROUPS)
    assert s["where"] == [{"field": "item", "op": "eq", "value": "Bánh mì thịt"}]
