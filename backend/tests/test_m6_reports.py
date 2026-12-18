"""Milestone 6: reports."""
import csv
import io


def test_estate_pdf_admin_and_manager(client, manager):
    r = client.get("/api/reports/estate.pdf")
    assert r.status_code == 200 and r.content[:5] == b"%PDF-" and "attachment" in r.headers["content-disposition"]
    m = manager.get("/api/reports/estate.pdf")
    assert m.status_code == 200 and m.content[:5] == b"%PDF-"


def test_building_pdf_scoped(client, manager):
    assert client.get("/api/reports/building/B-12.pdf").content[:5] == b"%PDF-"
    assert manager.get("/api/reports/building/B-01.pdf").status_code == 403
    assert manager.get("/api/reports/building/B-12.pdf").status_code == 200
    assert client.get("/api/reports/building/NOPE-1.pdf").status_code == 404


def _rows(resp):
    return list(csv.reader(io.StringIO(resp.text.lstrip("﻿"))))


def test_csv_exports_scoped(client, manager):
    b = _rows(client.get("/api/reports/buildings.csv"))
    assert b[0][0] == "id" and len(b) - 1 == len(client.get("/api/buildings").json())
    mb = _rows(manager.get("/api/reports/buildings.csv"))
    assert {r[0] for r in mb[1:]} == set(manager.get("/api/auth/me").json()["building_ids"]) & {x["id"] for x in client.get("/api/buildings").json()}
    ma = _rows(manager.get("/api/reports/alerts.csv"))
    assert all(r[1] in manager.get("/api/auth/me").json()["building_ids"] for r in ma[1:])
    assert manager.get("/api/reports/audit.csv").status_code == 403
    assert client.get("/api/reports/audit.csv").status_code == 200
    rd = _rows(client.get("/api/reports/readings.csv", params={"building_id": "B-12", "days": 2}))
    assert len(rd) <= 49 and rd[1][-1]   # provenance column filled
    assert manager.get("/api/reports/readings.csv", params={"building_id": "B-01"}).status_code == 403
    assert client.get("/api/reports/nope.csv").status_code == 404


def test_reports_are_audited(client):
    client.get("/api/reports/plans.csv")
    acts = [e["action"] for e in client.get("/api/admin/audit").json()["entries"]]
    assert "report_csv" in acts
