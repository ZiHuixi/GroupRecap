from app.view.present.person import behavior_maps


def row(key, ei, sn, tf, jp):
    return {"key": key, "axes": {"EI": ei, "SN": sn, "TF": tf, "JP": jp}}


def test_behavior_map_zero_boundaries_and_resource_ratio_above_one():
    rows = [row("a", 0, 0, 0, 0), row("b", .4, .2, 1.8, 1)]
    maps = behavior_maps(rows, {"EI": 0, "SN": 0, "TF": .6, "JP": .5})
    assert maps[0]["xSplit"] == 0
    assert maps[0]["points"][0]["x"] == 0
    assert maps[1]["xMax"] == 1.8
    assert maps[1]["xSplit"] == .5
    assert maps[1]["points"][1]["x"] == 1


def test_display_omission_does_not_rescale_the_cohort():
    low, high = row("a", .2, .1, .3, .5), row("b", .8, .4, 1.2, 1)
    cuts = {"EI": .3, "SN": .2, "TF": .6, "JP": .6}
    full = behavior_maps([low, high], cuts)
    partial = behavior_maps([low], cuts, [low, high])
    assert partial[0]["xMax"] == full[0]["xMax"]
    assert partial[0]["points"][0] == full[0]["points"][0]
