"""Bulk supply chain report and topology export endpoints (GeoJSON, CSV, and Excel XLSX).

Provides RFC 7946 GeoJSON FeatureCollection exports for GIS overlays, formula-safe CSV
tabular exports, and dependency-free OOXML multi-sheet Excel workbooks.
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import json
from typing import Any, Dict, Iterable, List, Literal, Optional, Sequence, Tuple
from xml.sax.saxutils import escape as xml_escape
import zipfile
from fastapi import APIRouter, Query, Response, status
from fastapi.responses import StreamingResponse

from src.schemas.graph import (
    NodeType,
    RiskLevel,
    ShippingRouteEdge,
    SupplyChainNode,
)
from src.services.synthetic_generator import SyntheticSupplyChainGenerator
import src.api.routes.graph as graph_state

router = APIRouter(prefix="/export", tags=["Data Export & Reporting"])

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _enum_str(value: Any) -> str:
    """Normalize Enum or primitive value cleanly to string."""
    if value is None:
        return ""
    return str(value.value if hasattr(value, "value") else value)


def _sanitize_spreadsheet_text(value: Any) -> str:
    """Neutralize potential CSV/Excel formula injection payloads on untrusted text fields."""
    text = _enum_str(value)
    if text and text[0] in _CSV_FORMULA_PREFIXES:
        return f"'{text}"
    return text


def _collect_export_dataset(
    risk_level: Optional[RiskLevel] = None,
    only_disrupted: bool = False,
    synthetic_nodes: Optional[int] = None,
    seed: int = 42,
) -> Tuple[List[SupplyChainNode], List[ShippingRouteEdge]]:
    """Collect live (or optional synthetic stress-scale) nodes and edges with filters."""
    if synthetic_nodes is not None:
        topo = SyntheticSupplyChainGenerator(seed=seed).generate_topology(node_count=synthetic_nodes)
        nodes = list(topo.nodes)
        edges = list(topo.edges)
    else:
        nodes = list(graph_state._MOCK_NODES.values())
        edges = list(graph_state._MOCK_EDGES.values())

    if risk_level is not None:
        target = _enum_str(risk_level).lower()
        nodes = [n for n in nodes if _enum_str(n.risk_level).lower() == target]
        allowed_ids = {n.id for n in nodes}
        edges = [e for e in edges if e.from_id in allowed_ids or e.to_id in allowed_ids]

    if only_disrupted:
        edges = [e for e in edges if e.active_disruption]

    return nodes, edges


def _compute_network_summary(
    nodes: Sequence[SupplyChainNode],
    edges: Sequence[ShippingRouteEdge],
) -> Dict[str, Any]:
    """Compute executive summary metrics matching the dashboard KPI calculations."""
    suppliers = sum(1 for n in nodes if n.node_type == NodeType.SUPPLIER)
    manufacturers = sum(1 for n in nodes if n.node_type == NodeType.MANUFACTURER)
    logistics = sum(1 for n in nodes if n.node_type in (NodeType.PORT, NodeType.WAREHOUSE))
    retailers = sum(1 for n in nodes if n.node_type == NodeType.RETAILER)
    disrupted_edges = sum(1 for e in edges if e.active_disruption)
    high_risk_nodes = sum(
        1 for n in nodes if n.risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL)
    )
    total_nodes = len(nodes) or 1
    total_edges = len(edges) or 1
    penalty = (high_risk_nodes / total_nodes) * 50.0 + (disrupted_edges / total_edges) * 30.0
    health_score = max(0.0, round(100.0 - penalty, 1))

    return {
        "total_nodes": len(nodes),
        "total_edges": len(edges),
        "total_suppliers": suppliers,
        "manufacturing_units": manufacturers,
        "distribution_centers": logistics,
        "retail_locations": retailers,
        "active_disruptions": disrupted_edges,
        "high_risk_node_count": high_risk_nodes,
        "network_health_score_pct": health_score,
    }


def _col_letter(index_zero_based: int) -> str:
    """Convert 0-based column index into Excel column letters (A, B, ..., AA)."""
    result = []
    idx = index_zero_based + 1
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        result.append(chr(65 + rem))
    return "".join(reversed(result))


def _render_worksheet_xml(rows: Sequence[Sequence[Any]]) -> str:
    """Serialize a 2D sequence of rows into minimal compliant SpreadsheetML worksheet XML."""
    row_xml_parts: List[str] = []
    for row_idx, row in enumerate(rows, start=1):
        cell_xml_parts: List[str] = []
        for col_idx, raw_val in enumerate(row):
            ref = f"{_col_letter(col_idx)}{row_idx}"
            if raw_val is None or raw_val == "":
                continue
            if isinstance(raw_val, bool):
                cell_xml_parts.append(f'<c r="{ref}" t="b"><v>{1 if raw_val else 0}</v></c>')
            elif isinstance(raw_val, (int, float)):
                cell_xml_parts.append(f'<c r="{ref}"><v>{raw_val}</v></c>')
            else:
                safe_text = xml_escape(_sanitize_spreadsheet_text(raw_val))
                cell_xml_parts.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{safe_text}</t></is></c>'
                )
        row_xml_parts.append(f'<row r="{row_idx}">{"".join(cell_xml_parts)}</row>')

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml_parts)}</sheetData>'
        "</worksheet>"
    )


def _build_xlsx_workbook(sheets: Sequence[Tuple[str, Sequence[Sequence[Any]]]]) -> bytes:
    """Generate a valid multi-sheet OOXML .xlsx binary workbook without external deps."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        override_entries = [
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
        ]
        sheet_tags: List[str] = []
        rel_tags: List[str] = [
            '<Relationship Id="rIdStyles" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/>'
        ]

        for idx, (sheet_name, rows) in enumerate(sheets, start=1):
            clean_name = xml_escape(sheet_name[:31] or f"Sheet{idx}")
            part_path = f"xl/worksheets/sheet{idx}.xml"
            zf.writestr(part_path, _render_worksheet_xml(rows))
            override_entries.append(
                f'<Override PartName="/{part_path}" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
            sheet_tags.append(f'<sheet name="{clean_name}" sheetId="{idx}" r:id="rId{idx}"/>')
            rel_tags.append(
                f'<Relationship Id="rId{idx}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{idx}.xml"/>'
            )

        content_types_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'{"".join(override_entries)}'
            "</Types>"
        )
        root_rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/>'
            "</Relationships>"
        )
        workbook_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets>{"".join(sheet_tags)}</sheets>'
            "</workbook>"
        )
        workbook_rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{"".join(rel_tags)}'
            "</Relationships>"
        )
        styles_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
            "</styleSheet>"
        )

        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", root_rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml)
        zf.writestr("xl/styles.xml", styles_xml)

    return buf.getvalue()


@router.get("/manifest", status_code=status.HTTP_200_OK)
async def get_export_manifest() -> Dict[str, Any]:
    """Describe supported bulk export endpoints and live supply chain counts."""
    nodes, edges = _collect_export_dataset()
    summary = _compute_network_summary(nodes, edges)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "formats": [
            {"format": "geojson", "endpoint": "/api/v1/export/geojson", "media_type": "application/geo+json"},
            {"format": "csv", "endpoint": "/api/v1/export/csv", "media_type": "text/csv"},
            {
                "format": "excel",
                "endpoint": "/api/v1/export/excel",
                "media_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            },
        ],
        "live_summary": summary,
    }


@router.get("/geojson", status_code=status.HTTP_200_OK)
async def export_supply_chain_geojson(
    risk_level: Optional[RiskLevel] = Query(None, description="Optional node risk level filter"),
    only_disrupted: bool = Query(False, description="When true, include only actively disrupted routes"),
    include_routes: bool = Query(True, description="Include LineString shipping corridor features"),
    synthetic_nodes: Optional[int] = Query(
        None,
        ge=10,
        le=5000,
        description="Optional synthetic graph node count for bulk export testing",
    ),
    download: bool = Query(True, description="Include Content-Disposition attachment header"),
) -> Response:
    """Export supply chain nodes and shipping corridors as an RFC 7946 GeoJSON FeatureCollection."""
    nodes, edges = _collect_export_dataset(
        risk_level=risk_level,
        only_disrupted=only_disrupted,
        synthetic_nodes=synthetic_nodes,
    )
    coords_by_id: Dict[str, List[float]] = {}
    features: List[Dict[str, Any]] = []

    facility_count = 0
    for node in nodes:
        if node.longitude is None or node.latitude is None:
            continue
        point_coords = [float(node.longitude), float(node.latitude)]
        coords_by_id[node.id] = point_coords
        facility_count += 1
        features.append({
            "type": "Feature",
            "id": node.id,
            "geometry": {
                "type": "Point",
                "coordinates": point_coords,
            },
            "properties": {
                "feature_kind": "facility",
                "id": node.id,
                "name": node.name,
                "node_type": _enum_str(node.node_type),
                "country": node.country,
                "location": node.location,
                "tier": node.tier,
                "status": _enum_str(node.status),
                "risk_level": _enum_str(node.risk_level),
                "capacity": node.capacity,
                "lead_time": node.lead_time,
                "key_output": node.key_output,
            },
        })

    route_count = 0
    if include_routes:
        for edge in edges:
            src_coords = coords_by_id.get(edge.from_id)
            dst_coords = coords_by_id.get(edge.to_id)
            if not src_coords or not dst_coords:
                continue
            route_count += 1
            features.append({
                "type": "Feature",
                "id": edge.id,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [src_coords, dst_coords],
                },
                "properties": {
                    "feature_kind": "shipping_route",
                    "id": edge.id,
                    "from_id": edge.from_id,
                    "to_id": edge.to_id,
                    "relationship_type": _enum_str(edge.type),
                    "transport_mode": _enum_str(edge.transport_mode),
                    "lead_time_days": edge.lead_time_days,
                    "risk_multiplier": edge.risk_multiplier,
                    "active_disruption": edge.active_disruption,
                    "notes": edge.notes or "",
                },
            })

    collection = {
        "type": "FeatureCollection",
        "metadata": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "feature_count": len(features),
            "facility_count": facility_count,
            "route_count": route_count,
        },
        "features": features,
    }
    headers: Dict[str, str] = {}
    if download:
        headers["Content-Disposition"] = 'attachment; filename="atmograph_supply_chain.geojson"'
    return Response(
        content=json.dumps(collection, indent=2),
        media_type="application/geo+json",
        headers=headers,
    )


def _iter_csv_rows(
    dataset: Literal["nodes", "edges", "routes", "disruptions"],
    nodes: Sequence[SupplyChainNode],
    edges: Sequence[ShippingRouteEdge],
) -> Iterable[List[Any]]:
    """Build CSV header and sanitized data rows for the selected dataset."""
    node_names = {n.id: n.name for n in nodes}

    if dataset == "nodes":
        yield [
            "NodeID", "Name", "Type", "Country", "Location", "Tier",
            "Status", "RiskLevel", "Capacity", "LeadTime", "TransitMethod",
            "KeyOutput", "Latitude", "Longitude",
        ]
        for n in nodes:
            yield [
                n.id,
                _sanitize_spreadsheet_text(n.name),
                _enum_str(n.node_type),
                _sanitize_spreadsheet_text(n.country),
                _sanitize_spreadsheet_text(n.location),
                _sanitize_spreadsheet_text(n.tier),
                _enum_str(n.status),
                _enum_str(n.risk_level),
                _sanitize_spreadsheet_text(n.capacity),
                _sanitize_spreadsheet_text(n.lead_time),
                _enum_str(n.transit_method),
                _sanitize_spreadsheet_text(n.key_output),
                n.latitude if n.latitude is not None else "",
                n.longitude if n.longitude is not None else "",
            ]
        return

    filtered_edges = (
        [e for e in edges if e.active_disruption]
        if dataset == "disruptions"
        else list(edges)
    )
    yield [
        "EdgeID", "RelationshipType", "FromNodeID", "FromFacility",
        "ToNodeID", "ToFacility", "TransitMethod", "LeadTimeDays",
        "RiskMultiplier", "ActiveDisruption", "Notes",
    ]
    for e in filtered_edges:
        yield [
            e.id,
            _enum_str(e.type),
            e.from_id,
            _sanitize_spreadsheet_text(node_names.get(e.from_id, e.from_id)),
            e.to_id,
            _sanitize_spreadsheet_text(node_names.get(e.to_id, e.to_id)),
            _enum_str(e.transport_mode),
            e.lead_time_days,
            e.risk_multiplier,
            e.active_disruption,
            _sanitize_spreadsheet_text(e.notes or ""),
        ]


@router.get("/csv", status_code=status.HTTP_200_OK)
async def export_supply_chain_csv(
    dataset: Literal["nodes", "edges", "routes", "disruptions"] = Query(
        "routes",
        description="Dataset view to export: nodes | edges | routes | disruptions",
    ),
    risk_level: Optional[RiskLevel] = Query(None, description="Optional node risk level filter"),
    only_disrupted: bool = Query(False, description="When true, include only actively disrupted routes"),
    synthetic_nodes: Optional[int] = Query(
        None,
        ge=10,
        le=5000,
        description="Optional synthetic graph node count for bulk CSV benchmarks",
    ),
) -> StreamingResponse:
    """Stream formula-safe UTF-8 CSV reports for nodes, shipping routes, or disruptions."""
    nodes, edges = _collect_export_dataset(
        risk_level=risk_level,
        only_disrupted=only_disrupted,
        synthetic_nodes=synthetic_nodes,
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    for row in _iter_csv_rows(dataset=dataset, nodes=nodes, edges=edges):
        writer.writerow(row)

    filename = f"atmograph_{dataset}_report.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/excel", status_code=status.HTTP_200_OK)
async def export_supply_chain_excel(
    risk_level: Optional[RiskLevel] = Query(None, description="Optional node risk level filter"),
    only_disrupted: bool = Query(False, description="When true, include only actively disrupted routes"),
    synthetic_nodes: Optional[int] = Query(
        None,
        ge=10,
        le=5000,
        description="Optional synthetic graph node count for multi-sheet workbook export",
    ),
) -> Response:
    """Export a multi-sheet OOXML Excel (.xlsx) workbook with Summary, Facilities, and Routes."""
    nodes, edges = _collect_export_dataset(
        risk_level=risk_level,
        only_disrupted=only_disrupted,
        synthetic_nodes=synthetic_nodes,
    )
    summary = _compute_network_summary(nodes, edges)
    generated_at = datetime.now(timezone.utc).isoformat()

    summary_rows: List[List[Any]] = [
        ["AtmoGraph Supply Chain Resilience Report", ""],
        ["Generated At (UTC)", generated_at],
        ["Filter: Risk Level", _enum_str(risk_level) or "ALL"],
        ["Filter: Only Disrupted Routes", only_disrupted],
        ["", ""],
        ["Metric", "Value"],
        ["Total Facilities", summary["total_nodes"]],
        ["Total Shipping Corridors", summary["total_edges"]],
        ["Suppliers", summary["total_suppliers"]],
        ["Manufacturing Units", summary["manufacturing_units"]],
        ["Distribution Centers & Ports", summary["distribution_centers"]],
        ["Retail Locations", summary["retail_locations"]],
        ["Active Route Disruptions", summary["active_disruptions"]],
        ["High / Critical Risk Nodes", summary["high_risk_node_count"]],
        ["Network Health Score (%)", summary["network_health_score_pct"]],
    ]

    facility_rows = list(_iter_csv_rows("nodes", nodes, edges))
    route_rows = list(_iter_csv_rows("routes", nodes, edges))

    xlsx_bytes = _build_xlsx_workbook([
        ("Executive_Summary", summary_rows),
        ("Facilities", facility_rows),
        ("Shipping_Routes", route_rows),
    ])

    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="atmograph_supply_chain_report.xlsx"'},
    )
