"""Citizen-experience fixes: plain-language errors and no dead links."""
import pytest

from helpers import insert_application


@pytest.mark.parametrize("path", ["/contact", "/grievance", "/rti", "/about"])
def test_footer_links_are_live(client, path):
    assert client.get(path).status_code == 200


def test_husband_fields_gated_to_widows_and_relabelled(client):
    # Step-2 personal details. The husband fields must only be shown to a
    # Female + Widowed applicant, relabelled for widows, and still submit
    # without JS (present in the DOM, gated progressively).
    with client.session_transaction() as s:
        s["verified_mobile"] = "9000000070"
    body = client.get("/form/1").data.decode()
    assert "Late husband" in body                      # relabelled
    assert "widows only" in body.lower()
    assert 'id="widow-fields"' in body                 # gated container
    assert "husband_name" in body and "husband_employer" in body  # still submittable
    # the progressive-enhancement script keys off gender + marital status
    assert "<script" in body and "gender" in body and "marital_status" in body
    assert "Widowed" in body and "Female" in body
    # the vague old guidance is gone
    assert "mandatory as applicable" not in body


def test_server_widow_rule_unchanged(db):
    # The UI change must not relax the server rule: a Widowed applicant still
    # must supply husband details, whatever the gender.
    import services
    with pytest.raises(services.SubmissionError) as ei:
        services.submit_application(
            db, mobile="9000000071", applicant_name="Widow Devi", dob="05/03/1960",
            village="V", block="B", bank_account="123", marital_status="Widowed",
            gender="Female")
    assert ei.value.code == "widow_details"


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
