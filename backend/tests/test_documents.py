import io

import docx
import pymupdf
import pytest


def _pdf(text):
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), text)
    return pdf.tobytes()


def _docx(text):
    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize(
    "name,content,expected",
    [
        ("policy.pdf", _pdf("Remote work policy allows 500 euros."), "Remote work policy"),
        ("leave.docx", _docx("Leave policy: 25 days."), "Leave policy"),
        ("note.txt", "Expense claims need approval.", "Expense claims"),
        ("page.html", "<html><script>bad()</script><p>Security training is yearly.</p></html>", "Security training"),
    ],
)
def test_upload_extracts_and_chunks(client, alice, upload, name, content, expected):
    doc = upload(alice, name, content)
    assert doc["status"] == "PROCESSED"
    chunks = client.get(f"/api/v1/documents/{doc['id']}/chunks", headers=alice).json()
    assert chunks["total"] >= 1 and expected in chunks["items"][0]["content"]
    assert "bad()" not in chunks["items"][0]["content"]


def test_rejects_unsupported_and_empty(client, alice):
    assert client.post("/api/v1/documents/upload", files={"file": ("x.exe", b"MZ")}, headers=alice).status_code == 400
    assert client.post("/api/v1/documents/upload", files={"file": ("x.txt", b"")}, headers=alice).status_code == 400


def test_list_get_and_access_control(client, alice, bob, admin, upload):
    doc = upload(alice, "a.txt", "Alice's private notes about salary.")
    assert client.get("/api/v1/documents/", headers=alice).json()["total"] == 1
    assert client.get("/api/v1/documents/", headers=bob).json()["total"] == 0
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=bob).status_code == 403
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=admin).status_code == 200
    assert client.get(f"/api/v1/documents/{doc['id']}/status", headers=alice).json()["status"] == "PROCESSED"


def test_soft_delete(client, alice, bob, upload):
    doc = upload(alice, "a.txt", "Leave policy text.")
    assert client.delete(f"/api/v1/documents/{doc['id']}", headers=bob).status_code == 403
    assert client.delete(f"/api/v1/documents/{doc['id']}", headers=alice).status_code == 200
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=alice).status_code == 404
    assert client.get("/api/v1/documents/", headers=alice).json()["total"] == 0
