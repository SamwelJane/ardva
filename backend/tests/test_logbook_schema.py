import pytest

from app.domain.document_workflow import VERSION_WORKFLOW
from app.domain.errors import Invalid
from app.domain.logbook_schema import check_values, validate_columns

COLUMNS = [
    {"key": "temp", "label": "Temperature", "type": "number", "unit": "°C", "min": 15, "max": 25, "decimals": 1,
     "required": True, "critical": True},
    {"key": "rh", "label": "Humidity", "type": "number", "unit": "%", "max": 65, "required": True},
    {"key": "read_on", "label": "Date", "type": "date", "required": True},
    {"key": "at", "label": "Time", "type": "time"},
    {"key": "status", "label": "Status", "type": "select", "options": ["OK", "Alarm"]},
    {"key": "clean", "label": "Area clean", "type": "boolean"},
    {"key": "note", "label": "Note", "type": "text", "max_length": 20},
]


def test_columns_are_normalised():
    clean = validate_columns(COLUMNS)
    assert clean[0] == {"key": "temp", "label": "Temperature", "type": "number", "required": True, "critical": True,
                        "unit": "°C", "decimals": 1, "min": 15.0, "max": 25.0}
    assert clean[6]["max_length"] == 20


@pytest.mark.parametrize("bad,fragment", [
    ([], "1 to 40"),
    ([{"key": "Temp", "label": "T", "type": "number"}], "key must be"),
    ([{"key": "a", "label": "Aa", "type": "number"}, {"key": "a", "label": "Bb", "type": "text"}], "used twice"),
    ([{"key": "a", "label": "Aa", "type": "colour"}], "type must be"),
    ([{"key": "a", "label": "Aa", "type": "number", "min": 5, "max": 1}], "lower limit"),
    ([{"key": "a", "label": "Aa", "type": "select", "options": ["one"]}], "2 to 30"),
    ([{"key": "a", "label": "Aa", "type": "text", "script": "x"}], "unknown settings"),
])
def test_bad_columns(bad, fragment):
    with pytest.raises(Invalid) as e:
        validate_columns(bad)
    text = e.value.message + " ".join(e.value.details.get("problems", []))
    assert fragment in text


def test_values_in_limits_without_critical_need_no_verification():
    cols = validate_columns([c for c in COLUMNS if not c.get("critical")] + [
        {"key": "temp", "label": "Temperature", "type": "number", "min": 15, "max": 25}])
    out = check_values(cols, {"rh": 50, "read_on": "2027-01-04", "temp": "21.5", "status": "OK", "clean": True,
                              "at": "08:05:00"}, verify_all=False, comment=None)
    assert out.values == {"rh": 50, "read_on": "2027-01-04", "temp": 21.5, "status": "OK", "clean": True, "at": "08:05"}
    assert out.excursions == {} and out.needs_verification is False


def test_critical_field_needs_verification():
    out = check_values(validate_columns(COLUMNS), {"temp": 20, "rh": 40, "read_on": "2027-01-04"}, verify_all=False,
                       comment=None)
    assert out.needs_verification


def test_excursion_is_recorded_flagged_and_needs_a_comment():
    cols = validate_columns(COLUMNS)
    with pytest.raises(Invalid) as e:
        check_values(cols, {"temp": 27, "rh": 70, "read_on": "2027-01-04"}, verify_all=False, comment="")
    assert set(e.value.details["fields"]) == {"temp", "rh"}
    out = check_values(cols, {"temp": 27, "rh": 70, "read_on": "2027-01-04"}, verify_all=False,
                       comment="Air conditioning reset; QA informed")
    assert out.values["temp"] == 27, "the reading is kept as read"
    assert out.excursions == {"temp": "above_limit", "rh": "above_limit"} and out.needs_verification


@pytest.mark.parametrize("values,field", [
    ({"rh": 40, "read_on": "2027-01-04"}, "temp"),
    ({"temp": "warm", "rh": 40, "read_on": "2027-01-04"}, "temp"),
    ({"temp": 20.25, "rh": 40, "read_on": "2027-01-04"}, "temp"),
    ({"temp": 20, "rh": 40, "read_on": "04/01/2027"}, "read_on"),
    ({"temp": 20, "rh": 40, "read_on": "2027-01-04", "status": "Maybe"}, "status"),
    ({"temp": 20, "rh": 40, "read_on": "2027-01-04", "clean": "yes"}, "clean"),
    ({"temp": 20, "rh": 40, "read_on": "2027-01-04", "note": "x" * 21}, "note"),
])
def test_bad_values(values, field):
    with pytest.raises(Invalid) as e:
        check_values(validate_columns(COLUMNS), values, verify_all=False, comment=None)
    assert field in e.value.details["fields"]


def test_unknown_fields_are_refused():
    with pytest.raises(Invalid) as e:
        check_values(validate_columns(COLUMNS), {"temp": 20, "rh": 40, "read_on": "2027-01-04", "hack": 1},
                     verify_all=False, comment=None)
    assert e.value.details["fields"] == ["hack"]


def test_document_workflow_shape():
    names = {t.name: t for t in VERSION_WORKFLOW.transitions}
    assert [names[n].signature for n in ("submit", "review", "approve", "release")] == \
        ["authored", "reviewed", "approved", "released"]
    assert all(names[n].requires_reason for n in ("return_review", "return_approval", "return_release", "retire"))
    assert not VERSION_WORKFLOW.can_edit("in_review") and VERSION_WORKFLOW.can_edit("draft")


def test_every_standard_library_logbook_is_a_valid_template():
    import json
    from pathlib import Path

    from app.domain.logbook_schema import validate_header

    lib = json.loads((Path(__file__).resolve().parents[2] / "db" / "data" / "logbook_library.json").read_text())
    assert len(lib["logbooks"]) == 120 and len(lib["categories"]) == 11
    for lb in lib["logbooks"]:
        assert validate_columns(lb["columns"]), lb["id"]
        validate_header(lb["header"])


CALC_COLUMNS = [
    {"key": "start", "label": "Start time", "type": "time", "required": True},
    {"key": "end", "label": "End time", "type": "time", "required": True},
    {"key": "total", "label": "Total time", "type": "calc", "unit": "min", "max": 480,
     "calc": {"op": "duration", "from": "start", "to": "end"}},
    {"key": "gross", "label": "Gross", "type": "number", "decimals": 3},
    {"key": "tare", "label": "Tare", "type": "number", "decimals": 3},
    {"key": "net", "label": "Net", "type": "calc", "decimals": 3, "calc": {"op": "difference", "a": "gross", "b": "tare"}},
    {"key": "avg", "label": "Average", "type": "calc", "calc": {"op": "average", "of": ["gross", "tare"]}},
]


def test_calculated_columns_are_computed_not_typed():
    cols = validate_columns(CALC_COLUMNS)
    out = check_values(cols, {"start": "08:10", "end": "10:40", "gross": "12.345", "tare": "2.100"},
                       verify_all=False, comment=None)
    assert out.values["total"] == 150 and out.values["net"] == 10.245 and out.values["avg"] == 7.2225
    with pytest.raises(Invalid) as e:
        check_values(cols, {"start": "08:10", "end": "10:40", "total": 999}, verify_all=False, comment=None)
    assert "total" in e.value.details["fields"]


def test_duration_past_midnight_and_limits_on_results():
    cols = validate_columns(CALC_COLUMNS)
    out = check_values(cols, {"start": "22:30", "end": "01:15"}, verify_all=False, comment=None)
    assert out.values["total"] == 165 and "net" not in out.values, "missing inputs leave the result empty"
    with pytest.raises(Invalid):
        check_values(cols, {"start": "06:00", "end": "15:00"}, verify_all=False, comment=None)
    out = check_values(cols, {"start": "06:00", "end": "15:00"}, verify_all=False, comment="Long run approved by QA")
    assert out.excursions == {"total": "above_limit"} and out.needs_verification


@pytest.mark.parametrize("bad", [
    {"key": "t", "label": "Total", "type": "calc", "calc": {"op": "duration", "from": "gross", "to": "end"}},
    {"key": "t", "label": "Total", "type": "calc", "calc": {"op": "power", "of": ["gross", "tare"]}},
    {"key": "t", "label": "Total", "type": "calc", "calc": {"op": "sum", "of": ["gross"]}},
    {"key": "t", "label": "Total", "type": "calc", "calc": {"op": "difference", "a": "gross", "b": "missing"}},
])
def test_bad_calculations(bad):
    with pytest.raises(Invalid):
        validate_columns([c for c in CALC_COLUMNS if c["type"] != "calc"] + [bad])
