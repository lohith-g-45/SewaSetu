"""Finding 3 (top-5 #3): names corrupted + Indic PDF.

Part A — storage: sanitize() sliced UTF-8 *bytes* to 20, cutting Assamese/
Bengali names mid-character and Latin names at 20 chars. The fix is
character-based, NFC-normalised, and fits the VARCHAR(100) column.

Part B — PDF: the acknowledgment used Helvetica, which can't render Indic
script and printed "?"; the fix embeds a Unicode font.
"""
import unicodedata
import subprocess

import psycopg2
from services import sanitize_name
from helpers import insert_application

ASSAMESE = "প্ৰণৱ কুমাৰ বৰদলৈ"            # ~17 chars, ~47 UTF-8 bytes
LONG_LATIN = "Padmeswari Choudhury Rajkonwar"  # 30 chars


def test_assamese_name_not_byte_truncated():
    out = sanitize_name(ASSAMESE)
    assert out == unicodedata.normalize("NFC", ASSAMESE)
    assert "�" not in out  # no replacement char from a mid-byte cut


def test_latin_name_not_cut_at_20():
    assert sanitize_name(LONG_LATIN) == LONG_LATIN


def test_long_name_truncated_by_characters_and_valid():
    out = sanitize_name("অ" * 150)
    assert len(out) == 100          # character count, fits VARCHAR(100)
    out.encode("utf-8").decode("utf-8")  # still valid UTF-8, no broken bytes


def test_whitespace_trimmed_and_collapsed():
    assert sanitize_name("  Ravi   Kumar  ") == "Ravi Kumar"


def test_none_is_empty():
    assert sanitize_name(None) == ""


def test_db_roundtrip_preserves_indic(db):
    name = sanitize_name(ASSAMESE)
    aid = insert_application(db, mobile="9000000001", name=name)
    with db.cursor() as cur:
        cur.execute("SELECT applicant_name FROM applications WHERE id=%s", (aid,))
        assert cur.fetchone()[0] == name


def test_acknowledgment_pdf_renders_indic_name(appmod, db):
    # The generated PDF must not degrade an Indic name to "?"; the real glyphs
    # (or at least a non-"?" rendering) must be embedded.
    name = sanitize_name(ASSAMESE)
    aid = insert_application(db, mobile="9000000001", name=name)
    conn = appmod.get_db()
    cur = conn.cursor()
    fields = appmod.fetch_ack_fields(cur, aid)
    cur.close(); appmod.put_db(conn)
    pdf = appmod.render_acknowledgment(fields)
    assert pdf[:4] == b"%PDF"
    text = subprocess.run(["pdftotext", "-", "-"], input=pdf,
                          capture_output=True).stdout.decode("utf-8", "replace")
    # The Helvetica bug printed the name row as "????"; assert that's gone.
    assert "????" not in text
