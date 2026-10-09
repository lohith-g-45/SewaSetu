"""Citizen-experience fixes: plain-language errors and no dead links."""
import pytest

from helpers import insert_application


@pytest.mark.parametrize("path", ["/contact", "/grievance", "/rti", "/about"])
def test_footer_links_are_live(client, path):
    assert client.get(path).status_code == 200


def test_missing_fields_message_is_specific(client, db):
    # Drive a submission with a verified session but missing name/dob.
    with client.session_transaction() as s:
        s["verified_mobile"] = "9000000001"
        s["form_data"] = {"village": "Kakotibari", "block": "Sonari",
                          "bank_account": "123", "marital_status": "Married"}
    r = client.post("/declaration", data={"agree": "1"}, follow_redirects=True)
    assert b"Something went wrong" not in r.data
    assert b"full name" in r.data and b"date of birth" in r.data


def test_deemed_approved_shown_in_plain_language(client, db):
    # A citizen must see a deemed approval as an approval, not a raw status code.
    app_id = insert_application(db, mobile="9000000055", status="DEEMED_APPROVED")
    with client.session_transaction() as s:
        s["owned_app_ids"] = [app_id]
    r = client.get("/application/%d" % app_id)
    assert r.status_code == 200
    assert "Approved (deemed under RTPS Act)".encode() in r.data
    assert b"DEEMED_APPROVED" not in r.data  # no raw enum leaks to the citizen
