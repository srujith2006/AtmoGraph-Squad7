"""Unit and API integration tests for Day 21 GeoJSON, CSV, and Excel bulk exports."""

from __future__ import annotations

import csv
import io
import xml.etree.ElementTree as ET
import zipfile
import pytest
from starlette.testclient import TestClient

from src.api.routes.export import _col_letter, _sanitize_spreadsheet_text


@pytest.mark.unit
def test_spreadsheet_formula_injection_and_column_letters():
    """Dangerous leading formula characters are prefixed cleanly and Excel letters roll over Z."""
    assert _sanitize_spreadsheet_text("=SUM(A1:A5)") == "'=SUM(A1:A5)"
    assert _sanitize_spreadsheet_text("+1+1") == "'+1+1"
    assert _sanitize_spreadsheet_text("-100") == "'-100"
    assert _sanitize_spreadsheet_text("@cmd") == "'@cmd"
    assert _sanitize_spreadsheet_text("Rotterdam Gateway") == "Rotterdam Gateway"

    assert _col_letter(0) == "A"
    assert _col_letter(25) == "Z"
    assert _col_letter(26) == "AA"


@pytest.mark.api
def test_export_manifest_endpoint(client: TestClient):
    """Verify GET /api/v1/export/manifest exposes all export formats and live metrics."""
    res = client.get("/api/v1/export/manifest")
    assert res.status_code == 200
    data = res.json()

    formats = {item["format"]: item["endpoint"] for item in data["formats"]}
    assert formats == {
        "geojson": "/api/v1/export/geojson",
        "csv": "/api/v1/export/csv",
        "excel": "/api/v1/export/excel",
    }
    assert data["live_summary"]["total_nodes"] >= 9
    assert data["live_summary"]["total_edges"] >= 8


@pytest.mark.api
def test_export_geojson_feature_collection_and_filters(client: TestClient):
    """Verify GeoJSON export returns Point facilities and LineString corridors matching filters."""
    res = client.get("/api/v1/export/geojson")
    assert res.status_code == 200
    assert "application/geo+json" in res.headers.get("content-type", "")
    assert 'filename="atmograph_supply_chain.geojson"' in res.headers.get("content-disposition", "")

    body = res.json()
    assert body["type"] == "FeatureCollection"
    assert body["metadata"]["facility_count"] >= 9
    assert body["metadata"]["route_count"] >= 8

    points = [f for f in body["features"] if f["geometry"]["type"] == "Point"]
    lines = [f for f in body["features"] if f["geometry"]["type"] == "LineString"]
    assert len(points) == body["metadata"]["facility_count"]
    assert len(lines) == body["metadata"]["route_count"]
    assert len(points[0]["geometry"]["coordinates"]) == 2
    assert len(lines[0]["geometry"]["coordinates"]) == 2

    # Filtered GeoJSON without attachment disposition
    res_filtered = client.get(
        "/api/v1/export/geojson?risk_level=High&only_disrupted=true&include_routes=false&download=false"
    )
    assert res_filtered.status_code == 200
    assert "content-disposition" not in res_filtered.headers
    filtered_body = res_filtered.json()
    assert filtered_body["metadata"]["route_count"] == 0
    for feat in filtered_body["features"]:
        assert feat["properties"]["risk_level"] == "High"

    # Bulk synthetic GeoJSON check
    res_bulk = client.get("/api/v1/export/geojson?synthetic_nodes=120")
    assert res_bulk.status_code == 200
    assert res_bulk.json()["metadata"]["facility_count"] == 120


@pytest.mark.api
def test_export_csv_datasets_and_validation(client: TestClient):
    """Verify CSV exports for nodes, routes, and active disruptions plus invalid dataset rejection."""
    res_nodes = client.get("/api/v1/export/csv?dataset=nodes")
    assert res_nodes.status_code == 200
    assert "text/csv" in res_nodes.headers.get("content-type", "")
    assert 'filename="atmograph_nodes_report.csv"' in res_nodes.headers.get("content-disposition", "")

    parsed_nodes = list(csv.reader(io.StringIO(res_nodes.text)))
    assert parsed_nodes[0][:4] == ["NodeID", "Name", "Type", "Country"]
    assert len(parsed_nodes) >= 10

    res_disrupted = client.get("/api/v1/export/csv?dataset=disruptions")
    assert res_disrupted.status_code == 200
    parsed_disrupted = list(csv.reader(io.StringIO(res_disrupted.text)))
    assert parsed_disrupted[0][0] == "EdgeID"
    assert len(parsed_disrupted) >= 3
    active_col = parsed_disrupted[0].index("ActiveDisruption")
    for row in parsed_disrupted[1:]:
        assert row[active_col] == "True"

    res_invalid = client.get("/api/v1/export/csv?dataset=parquet")
    assert res_invalid.status_code == 422


@pytest.mark.api
def test_export_excel_ooxml_multi_sheet_workbook(client: TestClient):
    """Verify Excel export produces a valid multi-sheet OOXML .xlsx package."""
    res = client.get("/api/v1/export/excel")
    assert res.status_code == 200
    assert (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        in res.headers.get("content-type", "")
    )
    assert 'filename="atmograph_supply_chain_report.xlsx"' in res.headers.get(
        "content-disposition", ""
    )
    assert res.content[:4] == b"PK\x03\x04"

    with zipfile.ZipFile(io.BytesIO(res.content), mode="r") as zf:
        names = set(zf.namelist())
        expected = {
            "[Content_Types].xml",
            "_rels/.rels",
            "xl/workbook.xml",
            "xl/_rels/workbook.xml.rels",
            "xl/styles.xml",
            "xl/worksheets/sheet1.xml",
            "xl/worksheets/sheet2.xml",
            "xl/worksheets/sheet3.xml",
        }
        assert expected.issubset(names)

        workbook_xml = zf.read("xl/workbook.xml").decode("utf-8")
        root = ET.fromstring(workbook_xml)
        sheet_names = [elem.attrib.get("name") for elem in root.iter() if elem.tag.endswith("sheet")]
        assert sheet_names == ["Executive_Summary", "Facilities", "Shipping_Routes"]

        # Ensure every worksheet parses cleanly as valid XML
        for sheet_file in ("sheet1.xml", "sheet2.xml", "sheet3.xml"):
            ET.fromstring(zf.read(f"xl/worksheets/{sheet_file}"))
