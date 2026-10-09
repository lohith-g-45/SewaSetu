"""Security fix: document upload.

Extension-only check, a 100 KB limit (UI promised "JPG or PDF, 5 MB"), and the
user-controlled filename flowing into the save path (traversal). Now: validate
by magic bytes, accept PDF and JPEG up to the advertised size, and store under
a generated name. Clear errors, no ERR_VAL_47.
"""
import io

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n"
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 50
NOT_ALLOWED = b"<html>not a document</html>"


def _verified(client):
    with client.session_transaction() as s:
        s["verified_mobile"] = "9000000001"


def _upload(client, filename, content):
    return client.post("/upload",
                       data={"document": (io.BytesIO(content), filename)},
                       content_type="multipart/form-data", follow_redirects=False)


def test_accepts_pdf(client):
    _verified(client)
    r = _upload(client, "proof.pdf", PDF)
    assert r.status_code == 302  # proceeds to declaration


def test_accepts_jpeg(client):
    _verified(client)
    r = _upload(client, "proof.jpg", JPEG)
    assert r.status_code == 302


def test_rejects_disguised_non_document(client):
    _verified(client)
    r = _upload(client, "proof.pdf", NOT_ALLOWED)  # .pdf name, wrong bytes
    assert r.status_code == 200
    assert b"ERR_VAL_47" not in r.data
    assert b"PDF" in r.data or b"JPG" in r.data or b"document" in r.data.lower()


def test_rejects_oversize(client):
    _verified(client)
    big = PDF + b"\x00" * (6 * 1024 * 1024)
    r = _upload(client, "big.pdf", big)
    assert r.status_code == 200
    assert b"ERR_VAL_47" not in r.data


def test_filename_traversal_neutralised(client):
    _verified(client)
    _upload(client, "../../../../etc/passwd.pdf", PDF)
    with client.session_transaction() as s:
        saved = s.get("doc_path", "")
    assert ".." not in saved
    assert "etc/passwd" not in saved
