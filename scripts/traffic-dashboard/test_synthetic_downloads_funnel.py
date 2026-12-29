import traffic_dashboard as td


def test_server_counts_drop_the_test_clicks():
    e = {"byDay": {"2026-12-28": {"public": 3, "buyer": 0, "people": 2}}, "public": {"Lenscrib-1.1.0.dmg": 5}}
    out = td.without_synthetic_downloads("lenscrib", e)
    assert out["byDay"]["2026-12-28"] == {"public": 2, "buyer": 0, "people": 1}
    assert out["public"] == {"Lenscrib-1.1.0.dmg": 4}


def test_server_counts_never_below_zero_and_other_apps_untouched():
    e = {"byDay": {"2026-12-28": {"public": 0, "buyer": 0}}, "public": {"a.dmg": 0}}
    assert td.without_synthetic_downloads("lenses", e)["byDay"]["2026-12-28"]["public"] == 0
    f = {"byDay": {"2026-12-28": {"public": 4}}, "public": {"x": 4}}
    assert td.without_synthetic_downloads("keyfeel", f)["byDay"]["2026-12-28"]["public"] == 4


def test_server_counts_come_off_the_downloaded_file_not_the_biggest():
    for app, name, other in (("lenscrib", "Lenscrib-1.1.0.dmg", "Lenscrib-1.0.0.dmg"),
                             ("lenses", "Lenses-1.4.1.dmg", "Lenses-1.3.0.dmg")):
        files = {other: 40, name: 3}
        out = td.without_synthetic_downloads(app, {"byDay": {"2026-12-28": {"public": 1}}, "public": files})
        assert out["public"] == {other: 40, name: 2}
        assert files == {other: 40, name: 3}  # input not mutated
        missing = td.without_synthetic_downloads(app, {"byDay": {"2026-12-28": {"public": 1}}, "public": {other: 40}})
        assert missing["public"] == {other: 40}


def test_funnel_drops_each_test_trial_inside_window():
    ch = {"direct": {"pageviews": 9, "trial": {"lenscrib": 1, "lenses": 2, "keyfeel": 1}}}
    out = td.without_synthetic_funnel(ch, "2026-12-28", 7)
    assert out["direct"]["trial"] == {"lenses": 1, "keyfeel": 1}
    assert out["direct"]["pageviews"] == 9
    assert ch["direct"]["trial"]["lenscrib"] == 1  # input not mutated


def test_funnel_ignores_window_without_test_day_and_other_channels():
    ch = {"direct": {"trial": {"lenscrib": 1}}, "youtube": {"trial": {"lenscrib": 1}}}
    assert td.without_synthetic_funnel(ch, "2026-12-27", 7)["direct"]["trial"] == {"lenscrib": 1}
    assert td.without_synthetic_funnel(ch, "2027-01-10", 7)["direct"]["trial"] == {"lenscrib": 1}
    assert td.without_synthetic_funnel(ch, "2026-12-28", 7)["youtube"]["trial"] == {"lenscrib": 1}
