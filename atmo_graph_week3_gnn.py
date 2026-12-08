import ast
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import networkx as nx
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error
from sklearn.model_selection import train_test_split

from atmo_graph_week3_nlp import process_row, SEVERITY_MAP


RISK_CLASSES = [
    "Port Congestion",
    "Shipment Backlog",
    "Port Closure / Restriction",
    "Weather / Storm Hazard",
    "Transport / Rail / Maritime Incident",
]

BASE_DELAY_HOURS = {
    "LOW": 6.0,
    "MEDIUM": 18.0,
    "HIGH": 36.0,
    "CRITICAL": 72.0,
}


def extract_feature_vector(record: Dict[str, Any]) -> np.ndarray:
    """Build deterministic tabular + NLP signal features for each incident node."""
    meta = record["metadata"]
    sev_str = meta.get("source_severity", "Moderate")
    sev_code = {"Minor": 1.0, "Moderate": 2.0, "Severe": 3.0, "Extreme": 4.0}.get(sev_str, 2.0)

    maritime = 1.0 if meta.get("maritime_label") else 0.0
    port_info = 1.0 if meta.get("contains_port_info") else 0.0
    num_ports = float(len(meta.get("found_ports", [])))
    num_entities = float(len(record.get("entities", [])))
    num_rels = float(len(record.get("relationships", [])))
    num_risks = float(len(record.get("detected_risks", [])))

    detected_names = {r["risk"] for r in record.get("detected_risks", [])}
    risk_one_hot = [1.0 if rc in detected_names else 0.0 for rc in RISK_CLASSES]

    # Explicit waiting time / hours / days signal from text if mentioned
    text = record.get("article", "")
    hours_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:-\s*(\d+(?:\.\d+)?))?\s*hours?", text, re.I)
    days_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:-\s*(\d+(?:\.\d+)?))?\s*days?", text, re.I)
    reported_hours = 0.0
    if hours_match:
        vals = [float(hours_match.group(1))]
        if hours_match.group(2):
            vals.append(float(hours_match.group(2)))
        reported_hours = float(np.mean(vals))
    elif days_match:
        vals = [float(days_match.group(1)) * 24.0]
        if days_match.group(2):
            vals.append(float(days_match.group(2)) * 24.0)
        reported_hours = float(np.mean(vals))

    return np.array(
        [
            sev_code / 4.0,
            maritime,
            port_info,
            min(num_ports, 5.0) / 5.0,
            min(num_entities, 15.0) / 15.0,
            min(num_rels, 10.0) / 10.0,
            min(num_risks, 5.0) / 5.0,
            min(reported_hours, 120.0) / 120.0,
            *risk_one_hot,
        ],
        dtype=np.float32,
    )


def derive_target_labels(record: Dict[str, Any]) -> Tuple[int, float]:
    """Derive delay risk class (0=Low, 1=Medium, 2=High) and expected delay hours from article signals."""
    meta = record["metadata"]
    sev_mapped = SEVERITY_MAP.get(meta.get("source_severity", "Moderate"), "MEDIUM")
    base_hrs = BASE_DELAY_HOURS[sev_mapped]
    num_risks = len(record.get("detected_risks", []))
    text = record.get("article", "")

    # Check if article explicitly mentions waiting hours/days
    hours_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:-\s*(\d+(?:\.\d+)?))?\s*hours?", text, re.I)
    days_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:-\s*(\d+(?:\.\d+)?))?\s*days?", text, re.I)
    if hours_match:
        vals = [float(hours_match.group(1))]
        if hours_match.group(2):
            vals.append(float(hours_match.group(2)))
        delay_hours = float(np.mean(vals))
    elif days_match:
        vals = [float(days_match.group(1)) * 24.0]
        if days_match.group(2):
            vals.append(float(days_match.group(2)) * 24.0)
        delay_hours = float(np.mean(vals))
    else:
        delay_hours = base_hrs + 4.0 * num_risks + (6.0 if meta.get("maritime_label") else 0.0)

    if num_risks == 0:
        delay_hours = min(delay_hours, 4.0)

    if delay_hours < 12.0:
        delay_class = 0  # LOW_DELAY
    elif delay_hours < 30.0:
        delay_class = 1  # MODERATE_DELAY
    else:
        delay_class = 2  # HIGH_DELAY

    return delay_class, round(delay_hours, 2)


def build_supply_chain_graph(records: List[Dict[str, Any]]) -> Tuple[nx.Graph, np.ndarray]:
    """Build a supply-chain graph connecting incidents sharing ports, facilities, or regions."""
    G = nx.Graph()
    for idx, rec in enumerate(records):
        G.add_node(
            idx,
            record_id=rec["record_id"],
            region=rec["metadata"].get("region") or "Unknown",
            ports=rec["metadata"].get("found_ports", []),
        )

    port_to_nodes: Dict[str, List[int]] = {}
    region_to_nodes: Dict[str, List[int]] = {}
    for idx, rec in enumerate(records):
        for p in rec["metadata"].get("found_ports", []):
            port_to_nodes.setdefault(p.lower(), []).append(idx)
        reg = (rec["metadata"].get("region") or "").lower()
        if reg:
            region_to_nodes.setdefault(reg, []).append(idx)

    # Strong edges between incidents sharing a port/location
    for _, nodes in port_to_nodes.items():
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                u, v = nodes[i], nodes[j]
                if G.has_edge(u, v):
                    G[u][v]["weight"] += 1.0
                else:
                    G.add_edge(u, v, weight=1.0, relation="SHARED_PORT")

    # Lighter edges between incidents in the same region (capped window to keep graph sparse)
    for _, nodes in region_to_nodes.items():
        for i in range(len(nodes)):
            for j in range(i + 1, min(i + 6, len(nodes))):
                u, v = nodes[i], nodes[j]
                if not G.has_edge(u, v):
                    G.add_edge(u, v, weight=0.35, relation="SHARED_REGION")

    n = len(records)
    adj = np.eye(n, dtype=np.float32)
    for u, v, d in G.edges(data=True):
        w = float(d.get("weight", 1.0))
        adj[u, v] = w
        adj[v, u] = w

    # Symmetric normalization: D^(-1/2) A D^(-1/2)
    deg = np.sum(adj, axis=1)
    deg_inv_sqrt = np.power(deg, -0.5, where=deg > 0)
    adj_norm = (adj * deg_inv_sqrt[:, None]) * deg_inv_sqrt[None, :]
    return G, adj_norm


class GraphConvLayer(nn.Module):
    """Pure-PyTorch Graph Convolutional Layer (A_norm @ X @ W + b)."""

    def __init__(self, in_features: int, out_features: int):
        super().__init__()
        self.linear = nn.Linear(in_features, out_features)

    def forward(self, x: torch.Tensor, adj_norm: torch.Tensor) -> torch.Tensor:
        support = self.linear(x)
        return torch.matmul(adj_norm, support)


class SupplyChainGNN(nn.Module):
    """Two-layer GCN for supply-chain delay classification & delay-hours regression."""

    def __init__(self, in_features: int, hidden_dim: int = 32, num_classes: int = 3):
        super().__init__()
        self.gcn1 = GraphConvLayer(in_features, hidden_dim)
        self.gcn2 = GraphConvLayer(hidden_dim, hidden_dim)
        self.relu = nn.ReLU()
        self.dropout = nn.Dropout(0.15)
        self.cls_head = nn.Linear(hidden_dim, num_classes)
        self.reg_head = nn.Linear(hidden_dim, 1)

    def forward(self, x: torch.Tensor, adj_norm: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        h = self.relu(self.gcn1(x, adj_norm))
        h = self.dropout(h)
        h = self.relu(self.gcn2(h, adj_norm))
        logits = self.cls_head(h)
        delay_hrs = torch.relu(self.reg_head(h)).squeeze(-1)
        return logits, delay_hrs


def compute_downstream_ripple(
    G: nx.Graph,
    records: List[Dict[str, Any]],
    pred_hours: np.ndarray,
    node_idx: int,
    decay: float = 0.45,
) -> List[Dict[str, Any]]:
    """Propagate predicted delay to 1-hop connected downstream ports/regions."""
    downstream: List[Dict[str, Any]] = []
    seen_targets = set()
    neighbors = sorted(
        G.neighbors(node_idx),
        key=lambda nb: G[node_idx][nb].get("weight", 0.0),
        reverse=True,
    )
    for nb in neighbors[:4]:
        edge_data = G[node_idx][nb]
        weight = float(edge_data.get("weight", 0.5))
        propagated_delay = round(float(pred_hours[node_idx]) * decay * min(weight, 1.0), 2)
        nb_rec = records[nb]
        target_ports = nb_rec["metadata"].get("found_ports") or [nb_rec["metadata"].get("region") or "Unknown"]
        target_label = target_ports[0]
        if target_label.lower() in seen_targets:
            continue
        seen_targets.add(target_label.lower())
        downstream.append(
            {
                "downstream_node": target_label,
                "linked_record_id": nb_rec["record_id"],
                "connection_type": edge_data.get("relation", "CONNECTED"),
                "predicted_downstream_delay_hours": propagated_delay,
                "ripple_risk_level": (
                    "HIGH" if propagated_delay >= 15.0 else ("MEDIUM" if propagated_delay >= 6.0 else "LOW")
                ),
            }
        )
    return downstream


def train_and_evaluate(
    csv_path: str = "GMRID_v3-test.csv",
    model_path: str = "atmograph_gnn_week3.pt",
    output_json_path: str = "AtmoGraph_Week3_GNN_Backend_Output.json",
    sample_indices: Optional[List[int]] = None,
    epochs: int = 120,
) -> Dict[str, Any]:
    torch.manual_seed(42)
    np.random.seed(42)

    df = pd.read_csv(csv_path)
    records = [process_row(row) for _, row in df.iterrows()]

    X_np = np.stack([extract_feature_vector(r) for r in records])
    y_cls_list, y_reg_list = zip(*(derive_target_labels(r) for r in records))
    y_cls_np = np.array(y_cls_list, dtype=np.int64)
    y_reg_np = np.array(y_reg_list, dtype=np.float32)

    G, adj_norm_np = build_supply_chain_graph(records)

    indices = np.arange(len(records))
    train_idx, test_idx = train_test_split(indices, test_size=0.2, random_state=42, stratify=y_cls_np)

    train_mask = torch.zeros(len(records), dtype=torch.bool)
    test_mask = torch.zeros(len(records), dtype=torch.bool)
    train_mask[train_idx] = True
    test_mask[test_idx] = True

    X = torch.tensor(X_np)
    adj_norm = torch.tensor(adj_norm_np)
    y_cls = torch.tensor(y_cls_np)
    y_reg = torch.tensor(y_reg_np)

    model = SupplyChainGNN(in_features=X.shape[1], hidden_dim=32, num_classes=3)
    optimizer = torch.optim.Adam(model.parameters(), lr=0.02, weight_decay=1e-4)
    ce_loss_fn = nn.CrossEntropyLoss()
    huber_loss_fn = nn.SmoothL1Loss()

    for _ in range(epochs):
        model.train()
        optimizer.zero_grad()
        logits, pred_hrs = model(X, adj_norm)
        loss_cls = ce_loss_fn(logits[train_mask], y_cls[train_mask])
        loss_reg = huber_loss_fn(pred_hrs[train_mask], y_reg[train_mask])
        loss = loss_cls + 0.08 * loss_reg
        loss.backward()
        optimizer.step()

    model.eval()
    with torch.no_grad():
        logits, pred_hrs = model(X, adj_norm)
        pred_cls_np = torch.argmax(logits, dim=-1).numpy()
        pred_hrs_np = pred_hrs.numpy()

    test_acc = float(accuracy_score(y_cls_np[test_idx], pred_cls_np[test_idx]))
    test_f1 = float(f1_score(y_cls_np[test_idx], pred_cls_np[test_idx], average="weighted"))
    test_mae = float(mean_absolute_error(y_reg_np[test_idx], pred_hrs_np[test_idx]))

    torch.save(
        {
            "state_dict": model.state_dict(),
            "in_features": X.shape[1],
            "hidden_dim": 32,
            "num_classes": 3,
        },
        model_path,
    )

    class_names = {0: "LOW_DELAY", 1: "MODERATE_DELAY", 2: "HIGH_DELAY"}
    if sample_indices is None:
        sample_indices = [1, 2, 3, 5, 10, 18, 25, 40, 65, 90, 120, 160, 210, 280, 360, 450, 580, 750]
    valid_samples = [i for i in sample_indices if 0 <= i < len(records)]

    output_records: List[Dict[str, Any]] = []
    for idx in valid_samples:
        rec = dict(records[idx])
        direct_delay = round(float(pred_hrs_np[idx]), 2)
        delay_tier = class_names[int(pred_cls_np[idx])]
        downstream = compute_downstream_ripple(G, records, pred_hrs_np, idx)
        rec["gnn_predictions"] = {
            "delay_risk_tier": delay_tier,
            "predicted_direct_delay_hours": direct_delay,
            "downstream_ripple_predictions": downstream,
            "model_version": "SupplyChainGNN-v1.0",
        }
        output_records.append(rec)

    Path(output_json_path).write_text(
        json.dumps(output_records, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    metrics = {
        "total_graph_nodes": int(G.number_of_nodes()),
        "total_graph_edges": int(G.number_of_edges()),
        "train_samples": int(len(train_idx)),
        "test_samples": int(len(test_idx)),
        "test_accuracy": round(test_acc, 4),
        "test_weighted_f1": round(test_f1, 4),
        "test_delay_mae_hours": round(test_mae, 2),
        "exported_records": len(output_records),
    }
    return metrics


if __name__ == "__main__":
    summary = train_and_evaluate()
    print("Week 3 GNN Training & Evaluation Summary:")
    print(json.dumps(summary, indent=2))
