from pathlib import Path

from tests.conftest import PNG_BYTES, FailingExtractor, upload


def test_upload_pdf_is_extracted_and_waits_for_review(client):
    response = upload(client)
    assert response.status_code == 202

    # O TestClient executa as background tasks antes de devolver a resposta.
    invoice = client.get(f"/api/invoices/{response.json()['id']}").json()
    assert invoice["status"] == "pending_review"
    assert invoice["data"]["invoice_number"] == "FT 2026/0142"
    assert invoice["data"]["total"] == "123.00"
    assert invoice["warnings"] == []


def test_upload_png_is_accepted(client):
    response = upload(client, PNG_BYTES, "foto.png", "image/png")
    assert response.status_code == 202


def test_rejects_unsupported_type(client):
    response = upload(client, b"texto", "nota.txt", "text/plain")
    assert response.status_code == 415


def test_rejects_content_that_does_not_match_declared_type(client):
    response = upload(client, b"isto nao e um pdf", "falso.pdf", "application/pdf")
    assert response.status_code == 415


def test_rejects_file_over_size_limit(client):
    big = b"%PDF" + b"0" * (1024 * 1024 + 1)
    response = upload(client, big)
    assert response.status_code == 413


def test_stored_file_name_ignores_user_supplied_path(client, tmp_path):
    upload(client, name="../../evil.pdf")
    stored = list((tmp_path / "uploads").iterdir())
    assert len(stored) == 1
    assert stored[0].parent == tmp_path / "uploads"


def test_failed_extraction_marks_invoice_as_failed_and_can_be_retried(make_client):
    client = make_client(FailingExtractor())
    invoice = client.get(f"/api/invoices/{upload(client).json()['id']}").json()
    assert invoice["status"] == "failed"
    assert invoice["error"] == "modelo indisponível"
    assert client.post(f"/api/invoices/{invoice['id']}/approve").status_code == 409

    retry = client.post(f"/api/invoices/{invoice['id']}/retry")
    assert retry.status_code == 202


def test_edit_recomputes_warnings(client):
    invoice_id = upload(client).json()["id"]
    data = client.get(f"/api/invoices/{invoice_id}").json()["data"]
    data["total"] = "999.00"

    response = client.patch(f"/api/invoices/{invoice_id}", json={"data": data})

    assert response.status_code == 200
    assert any("não bate com o total" in w for w in response.json()["warnings"])


def test_edit_rejects_invalid_currency(client):
    invoice_id = upload(client).json()["id"]
    data = client.get(f"/api/invoices/{invoice_id}").json()["data"]
    data["currency"] = "EURO"
    assert client.patch(f"/api/invoices/{invoice_id}", json={"data": data}).status_code == 422


def test_approve_then_edit_is_blocked(client):
    invoice_id = upload(client).json()["id"]
    approved = client.post(f"/api/invoices/{invoice_id}/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    data = approved.json()["data"]
    assert client.patch(f"/api/invoices/{invoice_id}", json={"data": data}).status_code == 409
    assert client.post(f"/api/invoices/{invoice_id}/approve").status_code == 409


def test_list_filters_by_status(client):
    approved_id = upload(client).json()["id"]
    upload(client)
    client.post(f"/api/invoices/{approved_id}/approve")

    approved = client.get("/api/invoices", params={"status": "approved"}).json()
    assert [i["id"] for i in approved] == [approved_id]
    assert len(client.get("/api/invoices").json()) == 2


def test_delete_removes_record_and_file(client, tmp_path):
    invoice_id = upload(client).json()["id"]
    assert client.delete(f"/api/invoices/{invoice_id}").status_code == 204
    assert client.get(f"/api/invoices/{invoice_id}").status_code == 404
    assert list(Path(tmp_path / "uploads").iterdir()) == []


def test_get_unknown_invoice_returns_404(client):
    assert client.get("/api/invoices/nao-existe").status_code == 404


def test_download_original_file(client):
    invoice_id = upload(client).json()["id"]
    response = client.get(f"/api/invoices/{invoice_id}/file")
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")


def test_export_csv_contains_only_approved_invoices(client):
    approved_id = upload(client).json()["id"]
    upload(client)
    client.post(f"/api/invoices/{approved_id}/approve")

    response = client.get("/api/invoices/export.csv")

    assert response.headers["content-type"].startswith("text/csv")
    lines = response.text.strip().splitlines()
    assert len(lines) == 2  # cabeçalho + 1 fatura aprovada
    assert "FT 2026/0142" in lines[1]


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}
