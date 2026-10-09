"""Finding 5 (top-5 #5): DOB day/month swap.

The form says DD/MM/YYYY but the parser tried %m/%d/%Y FIRST, so any day <= 12
was silently swapped -> wrong age, wrong eligibility, wrong DOB-based password.
The fix parses DD/MM/YYYY (and ISO) and never silently swaps; an impossible
date like 05/13/1960 is rejected, not reinterpreted.
"""
import datetime
import pytest

from services import parse_dob, age_on, is_eligible
from helpers import submit_full, find_by_mobile


def test_ddmmyyyy_is_day_first():
    assert parse_dob("05/03/1960") == datetime.date(1960, 3, 5)   # 5 March


def test_unambiguous_day_over_12():
    assert parse_dob("13/05/1960") == datetime.date(1960, 5, 13)


def test_iso_accepted():
    assert parse_dob("1960-03-05") == datetime.date(1960, 3, 5)


def test_impossible_date_rejected_not_swapped():
    with pytest.raises(ValueError):
        parse_dob("05/13/1960")  # month 13 -> reject, do NOT read as 13 May


def test_garbage_rejected():
    with pytest.raises(ValueError):
        parse_dob("not a date")


def test_age_on_application_date():
    assert age_on(datetime.date(1960, 1, 1), datetime.date(2026, 1, 1)) == 66
    # Birthday not yet reached on the application date.
    assert age_on(datetime.date(1966, 6, 1), datetime.date(2026, 5, 31)) == 59


def test_eligible_exactly_60_on_application_date():
    assert is_eligible(datetime.date(1966, 5, 31), datetime.date(2026, 5, 31), 60)
    assert not is_eligible(datetime.date(1966, 6, 1), datetime.date(2026, 5, 31), 60)


def test_submission_stores_day_first(client, db):
    submit_full(client, db, mobile="9000000055", dob="05/03/1960")  # 5 March
    _id, _name, dob, _status = find_by_mobile(db, "9000000055")
    assert dob == datetime.date(1960, 3, 5)
