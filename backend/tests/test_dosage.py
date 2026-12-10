from dosage import parse_dosage


def rep(d):
    return d["timing"]["repeat"]


def test_2x1_unicode_times():
    r = parse_dosage("2×1")
    assert r["ok"]
    d = r["dosage"][0]
    assert rep(d)["frequency"] == 2 and rep(d)["period"] == 1 and rep(d)["periodUnit"] == "d"
    assert d["doseAndRate"][0]["doseQuantity"]["value"] == 1
    assert d["text"] == "2×1"            # original text always kept
    assert r["summary"] == "1 unit, 2 times per day"


def test_2x1_ascii():
    assert parse_dosage("2x1")["dosage"][0]["timing"]["repeat"]["frequency"] == 2


def test_1_0_1_morning_evening():
    r = parse_dosage("1-0-1")
    d = r["dosage"][0]
    assert len(r["dosage"]) == 1
    assert rep(d)["when"] == ["MORN", "EVE"] and rep(d)["frequency"] == 2
    assert d["doseAndRate"][0]["doseQuantity"]["value"] == 1


def test_3x1_tbl():
    d = parse_dosage("3x1 tbl")["dosage"][0]
    assert rep(d)["frequency"] == 3
    assert d["doseAndRate"][0]["doseQuantity"]["unit"] == "tablet"
    assert d["text"] == "3x1 tbl"


def test_po_potrebi():
    d = parse_dosage("po potrebi")["dosage"][0]
    assert d["asNeededBoolean"] is True and "timing" not in d


def test_tbl_alone_is_unparseable():
    r = parse_dosage("tbl")
    assert r["ok"] is False and "reason" in r


def test_unequal_doses_split():
    r = parse_dosage("1-0-2")
    assert len(r["dosage"]) == 2
