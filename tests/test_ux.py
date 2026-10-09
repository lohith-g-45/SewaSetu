"""Citizen-experience fixes: plain-language errors and no dead links."""
import pytest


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
