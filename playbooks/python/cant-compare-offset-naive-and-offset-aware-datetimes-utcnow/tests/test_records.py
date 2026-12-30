from __future__ import annotations

import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
TITLE_ERROR = "can't compare offset-naive and offset-aware datetimes"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_host_record():
    host = load("01_host")
    assert host["python"] == "3.12.16"
    assert host["kernel"].startswith("6.12")
    assert host["cpus"] == 4
    assert host["uid"] == 1000
    assert host["sqlite"] == "3.46.1"
    assert host["python313_installed"] is False
    assert host["python313_path"] == "not found"


def test_experiment_a_counts():
    record = load("02_ops")
    summary = record["summary"]
    assert record["order"] == ["lt", "sub", "eq", "in", "sorted", "max", "dict"]
    assert summary["ops"] == 7 and summary["runs_each"] == 5
    assert summary["total_runs"] == 35
    assert summary["identical_all"] == 7
    assert summary["typeerror"] == 4
    assert summary["compare_errors"] == 3
    assert summary["subtract_errors"] == 1


def test_experiment_a_pair_is_the_same_instant():
    ops = load("02_ops")["ops"]
    assert ops["lt"]["naive"] == "2026-12-30T12:00:00"
    assert ops["lt"]["aware"] == "2026-12-30T12:00:00+00:00"


@pytest.mark.parametrize("op", ["lt", "sorted", "max"])
def test_ordering_ops_raise_the_title_error(op):
    row = load("02_ops")["ops"][op]
    assert row["outcome"] == "TypeError"
    assert row["message"] == TITLE_ERROR
    assert row["identical_runs"] == 5


def test_subtraction_has_its_own_wording():
    row = load("02_ops")["ops"]["sub"]
    assert row["outcome"] == "TypeError"
    assert row["message"] == "can't subtract offset-naive and offset-aware datetimes"


def test_equality_and_membership_return_false():
    ops = load("02_ops")["ops"]
    assert ops["eq"]["outcome"] == "returned" and ops["eq"]["value_repr"] == "False"
    assert ops["in"]["outcome"] == "returned" and ops["in"]["value_repr"] == "False"


def test_dict_lookup_raises_keyerror_not_typeerror():
    row = load("02_ops")["ops"]["dict"]
    assert row["outcome"] == "KeyError"
    assert "2026, 12, 30, 12, 0" in row["message"]


def test_experiment_b_timezone_errors():
    record = load("03_tz")
    summary = record["summary"]
    assert record["order"] == ["UTC", "Europe/London", "Asia/Seoul", "America/New_York",
                               "Asia/Kolkata"]
    assert summary["timezones"] == 5 and summary["runs_each"] == 5
    assert summary["total_runs"] == 25
    assert summary["identical_all"] == 5
    assert summary["utc_error"] == 0
    assert summary["london_error"] == 0
    assert summary["seoul_error"] == -32400
    assert summary["newyork_error"] == 18000
    assert summary["kolkata_error"] == -19800
    assert summary["max_abs"] == 32400


def test_experiment_b_dst_rows():
    summary = load("03_tz")["summary"]
    assert summary["london_summer"] == -3600
    assert summary["newyork_summer"] == 14400
    assert summary["seoul_summer"] == -32400
    assert load("03_tz")["tz"]["Europe/London"]["tzname"] == ["GMT", "BST"]


def test_experiment_c_round_trip():
    record = load("04_sqlite")
    cases = record["cases"]
    assert record["summary"]["cases"] == 3
    assert record["summary"]["identical_all"] == 3
    assert cases["naive"]["stored_text"] == "2026-12-30 12:00:00"
    assert cases["naive"]["read_outcome"] == "returned"
    assert cases["naive"]["read_is_naive"] is True
    assert cases["aware_us0"]["stored_text"] == "2026-12-30 12:00:00+00:00"
    assert cases["aware_us0"]["read_outcome"] == "ValueError"
    assert "00+00" in cases["aware_us0"]["read_message"]
    assert cases["aware_us5"]["read_outcome"] == "returned"
    assert cases["aware_us5"]["read_is_naive"] is True
    assert cases["aware_us5"]["read_value_iso"] == "2026-12-30T12:00:00.000005"


def test_sqlite_deprecation_warnings_recorded():
    cases = load("04_sqlite")["cases"]
    assert cases["naive"]["insert_warnings"] == ["DeprecationWarning"]
    assert cases["naive"]["read_warnings"] == ["DeprecationWarning"]


def test_astimezone_versus_replace():
    extra = load("05_extra")
    assert extra["astimezone"]["UTC"]["diff_s"] == 0
    assert extra["astimezone"]["Asia/Seoul"]["diff_s"] == -32400
    assert extra["astimezone"]["America/New_York"]["diff_s"] == 18000
    assert extra["astimezone"]["Asia/Seoul"]["astimezone"] == "2026-12-30T03:00:00+00:00"
    assert extra["astimezone"]["Asia/Seoul"]["replace"] == "2026-12-30T12:00:00+00:00"


def test_utcnow_warning_depends_on_how_the_module_is_run():
    warnings_rows = load("05_extra")["warnings"]
    assert warnings_rows["direct"]["warnings"] == 1
    assert warnings_rows["import"]["warnings"] == 0
    assert warnings_rows["import_always"]["warnings"] == 1
    assert "utcnow() is deprecated" in warnings_rows["direct"]["message"]


def test_strptime_z_literal_is_naive_and_percent_z_is_aware():
    strptime = load("05_extra")["strptime"]
    assert strptime["literal_z_tzinfo"] == "None"
    assert strptime["literal_z"] == "2026-12-30T12:00:00"
    assert strptime["percent_z_tzinfo"] == "UTC"
    assert strptime["fromisoformat_tzinfo"] == "UTC"


def test_quickfix_changes_one_line_and_after_runs():
    record = load("06_quickfix")
    assert record["meta"]["changed_lines"] == [8]
    assert len(record["meta"]["diff"]) == 2
    assert "2099-12-31T23:59:59+00:00" in "\n".join(record["meta"]["before"])
    assert "2099-12-31T23:59:59+00:00" in "\n".join(record["meta"]["after"])
    assert record["meta"]["layouts"] == {
        "before": "    now = datetime.datetime.utcnow()",
        "after": "    now = datetime.datetime.now(datetime.timezone.utc)",
        "replace": "    now = datetime.datetime.utcnow().replace(tzinfo=datetime.timezone.utc)",
        "astimezone": "    now = datetime.datetime.utcnow().astimezone(datetime.timezone.utc)",
    }
    summary = record["summary"]
    assert summary["before_rc"] == 1
    assert summary["after_rc"] == 0
    assert summary["replace_rc"] == 0 and summary["astimezone_rc"] == 0
    utc = record["direct"]["UTC"]
    assert utc["before"]["stderr_last"] == f"TypeError: {TITLE_ERROR}"
    assert utc["after"]["stdout"] == "expired: False"
    assert utc["before"]["identical_runs"] == 5
    assert utc["after"]["identical_runs"] == 5
    assert summary["before_warnings"] == 1 and summary["after_warnings"] == 0
    assert summary["direct_identical_all"] == 12
    assert summary["import_identical_all"] == 12
    assert summary["import_before_rc"] == 1
    assert summary["import_after_stdout"] == "expired: False"
    assert summary["shift_utc"] == 0
    assert summary["shift_seoul"] == -32400
    assert summary["shift_newyork"] == 18000
    assert summary["total_runs"] == 135


def test_safe_sqlite_round_trip():
    record = load("10_sqlite_safe")
    summary = record["summary"]
    assert summary["adapter_runs"] == 20 and summary["epoch_runs"] == 15
    assert summary["adapter_warnings"] == 0
    assert summary["aware_us0_read"] == "2026-12-30T12:00:00+00:00"
    assert summary["aware_us5_read"] == "2026-12-30T12:00:00.000005+00:00"
    assert summary["aware_kst_stored"] == "2026-12-30T12:00:00+00:00"
    assert summary["naive_error"] == "ValueError: refusing to store a naive datetime"
    assert summary["epoch_value"] == 1798632000
    assert summary["epoch_read"] == "2026-12-30T12:00:00+00:00"
    assert summary["checks_ok"] == len(summary["checks"])
    for tz in record["epoch_order"]:
        assert record["epoch"][tz]["identical_runs"] == 5
        assert record["epoch"][tz]["read_value_iso"] == "2026-12-30T12:00:00+00:00"


def test_tzguard_edge_cases():
    record = load("12_edges")
    cases = record["cases"]
    assert record["summary"]["cases"] == 10
    assert record["summary"]["ok"] == 10
    assert record["summary"]["identical_all"] == 10
    assert cases["fold_raw"]["subtract_s"] == 0.0
    assert cases["fold_raw"]["eq"] is True
    assert cases["fold_tzguard"]["delta_seconds"] == -3600.0
    assert cases["fold_tzguard"]["compare"] == -1
    assert cases["date_object"]["is_aware"] == "TypeError: expected datetime, got date"
    assert cases["none_tzinfo"]["is_aware"] is False
    assert cases["parse_fraction"]["long"] == "2026-12-30T12:00:00.123456+00:00"
    assert cases["assume_string"]["error"] == "TypeError: assume must be a tzinfo, got str"
    for name in record["order"]:
        assert cases[name]["ok"] is True
        assert cases[name]["identical_runs"] == 5


def test_sources_all_verified():
    sources = load("05_sources")
    assert sources["docs_total"] == 12
    assert sources["source_total"] == 6
    assert sources["verified"] == 18
    assert sources["missing"] == []
    for record in sources["source_quotes"]:
        assert record["found"] is True
        assert record["start"] <= record["end"]


def test_module_cli_and_checks():
    module = load("07_module")
    assert module["summary"]["cli_rows"] == 14
    assert module["summary"]["cli_ok"] == 14
    assert module["summary"]["checks_ok"] == module["summary"]["checks"]
    assert module["cli"]["mixed_z"]["returncode"] == 2
    assert module["cli"]["single_naive"]["returncode"] == 3
    assert module["cli"]["both_naive"]["returncode"] == 3
    assert module["cli"]["both_aware"]["stdout_first"] == "both-aware: a - b = 32400 s"
    assert module["cli"]["assume_half_hour"]["stdout_first"] == (
        "assumed: a - b = -1800 s after applying assume")
    assert module["cli"]["assume_out_of_range"]["returncode"] == 1
    assert "--assume-hours" in module["cli"]["assume_out_of_range"]["stderr_head"]
    assert module["cli"]["assume_not_number"]["returncode"] == 1
    assert "invalid float value" in module["cli"]["assume_not_number"]["stderr_head"]
    assert module["cli"]["no_arguments"]["returncode"] == 1
    assert "the following arguments are required: --a" in module["cli"]["no_arguments"]["stderr_head"]
    assert module["constants"] == {"exit_ok": 0, "exit_mixed": 2, "exit_naive": 3,
                                  "exit_input": 1}


def test_repr_and_hash_record():
    record = load("13_repr_hash")
    row = record["row"]
    assert row["identical_runs"] == 5
    assert row["naive_repr"] == "datetime.datetime(2026, 12, 30, 12, 0)"
    assert row["aware_repr"] == (
        "datetime.datetime(2026, 12, 30, 12, 0, tzinfo=datetime.timezone.utc)")
    assert row["naive_str"] == "2026-12-30 12:00:00"
    assert row["aware_str"] == "2026-12-30 12:00:00+00:00"
    assert row["naive_repr_has_tzinfo"] is False
    assert row["aware_repr_has_offset_text"] is False
    assert row["hash_equal"] is False
    assert row["hash_aware_kst_equal"] is True
    assert record["summary"]["hash_equal_count"] == 0
    assert record["summary"]["hash_aware_kst_equal_count"] == 5


def test_ecosystem_record():
    record = load("14_ecosystem")
    row = record["row"]
    assert row["identical_runs"] == 5
    assert row["pandas"] == "3.1.1"
    assert row["naive_tzinfo"] == "None"
    assert row["localized_iso"] == "2026-12-30T12:00:00+00:00"
    assert row["converted_iso"] == "2026-12-30T21:00:00+09:00"
    assert row["lt_outcome"] == "TypeError"
    assert row["lt_message"] == "Cannot compare tz-naive and tz-aware timestamps"
    assert row["eq_outcome"] == "False"
    assert record["summary"]["installed"] == {"django": False, "boto3": False, "botocore": False,
                                             "psycopg": False, "psycopg2": False, "pandas": True}

