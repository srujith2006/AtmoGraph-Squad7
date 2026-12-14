"""2-Layer GraphSAGE Node-Regression Model & Trainer for Supply Chain Ripple Delay Prediction.

Trains a multi-hop message-passing Graph Neural Network to regress continuous downstream
transit delay days per supply chain facility from upstream disruption features, echelon tier,
capacity utilization, and edge risk multipliers. Persists calibrated weights in UTF-8 JSON
at `models/gnn_ripple_predictor.pt` (pickle-free for Bandit SAST safety).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import random
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.core.logging import get_logger
from src.schemas.graph import (
    DisruptionSeverity,
    NodeStatus,
    NodeType,
    RiskLevel,
    ShippingRouteEdge,
    SupplyChainNode,
)

logger = get_logger("atmograph.ml.gnn_trainer")

FEATURE_NAMES: Tuple[str, ...] = (
    "echelon_tier_norm",
    "risk_level_score",
    "disrupted_state",
    "capacity_stress",
    "lead_time_norm",
    "inbound_disruption_ratio",
    "inbound_risk_mult_norm",
    "upstream_shock_signal",
)

_TIER_SCORES: Dict[str, float] = {
    "supplier": 0.20,
    "port": 0.45,
    "manufacturer": 0.65,
    "warehouse": 0.80,
    "retailer": 0.95,
    "customer": 1.00,
}

_RISK_SCORES: Dict[str, float] = {
    "Low": 0.15,
    "Medium": 0.45,
    "High": 0.80,
    "Critical": 1.00,
}

_SEVERITY_BASE_SHOCK: Dict[str, float] = {
    "LOW": 0.25,
    "MEDIUM": 0.50,
    "HIGH": 0.78,
    "CRITICAL": 1.00,
}

_NUMBER_RE = re.compile(r"(\d+(?:\.\d+)?)")


def _enum_str(value: Any) -> str:
    return str(value.value if hasattr(value, "value") else value)


def _parse_numeric(text: Optional[str], default: float) -> float:
    if not text:
        return default
    match = _NUMBER_RE.search(str(text))
    return float(match.group(1)) if match else default


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _clip(val: float, limit: float = 5.0) -> float:
    return max(-limit, min(limit, val))


def extract_graph_feature_matrix(
    nodes: Sequence[SupplyChainNode],
    edges: Sequence[ShippingRouteEdge],
    epicenter_node_id: Optional[str] = None,
    severity: DisruptionSeverity = DisruptionSeverity.HIGH,
) -> Tuple[List[str], List[List[float]], Dict[str, List[Tuple[str, float]]]]:
    """Build node feature vectors X and normalized incoming adjacency from topology."""
    node_ids = [n.id for n in nodes]
    incoming: Dict[str, List[Tuple[str, float]]] = {nid: [] for nid in node_ids}
    outgoing: Dict[str, List[str]] = {nid: [] for nid in node_ids}
    disrupted_in: Dict[str, int] = {nid: 0 for nid in node_ids}
    risk_sum_in: Dict[str, float] = {nid: 0.0 for nid in node_ids}

    for edge in edges:
        if edge.from_id in outgoing and edge.to_id in incoming:
            weight = min(2.0, max(0.2, (edge.lead_time_days / 15.0) * (edge.risk_multiplier / 2.0)))
            incoming[edge.to_id].append((edge.from_id, weight))
            outgoing[edge.from_id].append(edge.to_id)
            risk_sum_in[edge.to_id] += float(edge.risk_multiplier)
            if edge.active_disruption:
                disrupted_in[edge.to_id] += 1

    # Propagate normalized epicenter shock decay across reachable paths
    shock_map: Dict[str, float] = {nid: 0.0 for nid in node_ids}
    if epicenter_node_id and epicenter_node_id in outgoing:
        sev_key = _enum_str(severity).upper()
        base_shock = _SEVERITY_BASE_SHOCK.get(sev_key, 0.75)
        shock_map[epicenter_node_id] = base_shock
        queue = deque([(epicenter_node_id, 0, base_shock)])
        visited = {epicenter_node_id}
        while queue:
            curr, hop, sig = queue.popleft()
            if hop >= 10:
                continue
            for nxt in outgoing.get(curr, []):
                nxt_sig = sig * 0.82
                if nxt_sig > shock_map[nxt]:
                    shock_map[nxt] = nxt_sig
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append((nxt, hop + 1, nxt_sig))

    features: List[List[float]] = []
    for node in nodes:
        tier_score = _TIER_SCORES.get(_enum_str(node.node_type).lower(), 0.5)
        risk_score = _RISK_SCORES.get(_enum_str(node.risk_level), 0.3)
        status_str = _enum_str(node.status)
        disrupted_flag = 1.0 if status_str in ("Disrupted", "Degraded") else 0.0
        cap_pct = min(100.0, max(0.0, _parse_numeric(node.capacity, 85.0)))
        capacity_stress = round((100.0 - cap_pct) / 100.0, 4)
        lead_days = min(45.0, max(0.0, _parse_numeric(node.lead_time, 7.0)))
        lead_norm = round(lead_days / 30.0, 4)

        in_deg = len(incoming[node.id])
        in_dis_ratio = round(disrupted_in[node.id] / in_deg, 4) if in_deg else 0.0
        in_risk_norm = round((risk_sum_in[node.id] / (in_deg * 5.0)), 4) if in_deg else 0.2
        shock = round(shock_map.get(node.id, 0.0), 4)

        features.append([
            tier_score,
            risk_score,
            disrupted_flag,
            capacity_stress,
            lead_norm,
            in_dis_ratio,
            min(1.5, in_risk_norm),
            shock,
        ])

    return node_ids, features, incoming


def _compute_reference_delay_targets(
    node_ids: Sequence[str],
    features: Sequence[Sequence[float]],
    incoming: Dict[str, List[Tuple[str, float]]],
) -> List[float]:
    """Generate physics-informed ground-truth multi-hop delay targets for node regression."""
    targets: List[float] = []
    feat_by_id = {nid: vec for nid, vec in zip(node_ids, features)}
    for nid, vec in zip(node_ids, features):
        neighbors = incoming.get(nid, [])
        if neighbors:
            mean_up_shock = sum(feat_by_id[u][7] * w for u, w in neighbors) / len(neighbors)
            mean_up_risk = sum(feat_by_id[u][1] for u, _ in neighbors) / len(neighbors)
        else:
            mean_up_shock = 0.0
            mean_up_risk = vec[1]

        delay = (
            38.0 * vec[7]
            + 16.0 * mean_up_shock
            + 11.0 * vec[5]
            + 7.5 * vec[3]
            + 6.0 * vec[4]
            + 5.0 * mean_up_risk
        )
        targets.append(round(max(0.5, delay), 3))
    return targets


@dataclass
class TrainingReport:
    """Validation and serialization metrics produced after GNN training."""

    epochs: int
    sample_count: int
    final_train_mse: float
    val_mae_days: float
    val_rmse_days: float
    r2_score: float
    checkpoint_path: str
    trained_at: str


class GraphSAGERippleRegressor:
    """Two-layer GraphSAGE node-regression network implemented in portable pure Python."""

    def __init__(
        self,
        in_dim: int = len(FEATURE_NAMES),
        hidden_dim: int = 8,
        seed: int = 42,
    ) -> None:
        self.in_dim = in_dim
        self.hidden_dim = hidden_dim
        rng = random.Random(seed)  # nosec B311 - deterministic ML weight initialization

        def _mat(rows: int, cols: int, scale: float) -> List[List[float]]:
            return [[rng.uniform(-scale, scale) for _ in range(cols)] for _ in range(rows)]

        s1 = math.sqrt(2.0 / (in_dim * 2))
        s2 = math.sqrt(2.0 / (hidden_dim * 2))

        self.w_self_1 = _mat(hidden_dim, in_dim, s1)
        self.w_neigh_1 = _mat(hidden_dim, in_dim, s1)
        self.b_1 = [0.05] * hidden_dim

        self.w_self_2 = _mat(hidden_dim, hidden_dim, s2)
        self.w_neigh_2 = _mat(hidden_dim, hidden_dim, s2)
        self.b_2 = [0.05] * hidden_dim

        self.w_out = [rng.uniform(0.1, 0.5) for _ in range(hidden_dim)]
        self.b_out = 2.0

        self.metadata: Dict[str, Any] = {
            "architecture": "2-Layer GraphSAGE Node Regressor",
            "in_dim": in_dim,
            "hidden_dim": hidden_dim,
            "feature_names": list(FEATURE_NAMES),
            "val_mae_days": 0.0,
            "val_rmse_days": 0.0,
            "r2_score": 0.0,
            "epochs": 0,
            "trained_at": None,
        }

    def _aggregate_neighbors(
        self,
        node_ids: Sequence[str],
        hidden: Sequence[Sequence[float]],
        incoming: Dict[str, List[Tuple[str, float]]],
        dim: int,
    ) -> List[List[float]]:
        idx_by_id = {nid: idx for idx, nid in enumerate(node_ids)}
        agg: List[List[float]] = []
        for nid in node_ids:
            neighbors = incoming.get(nid, [])
            if not neighbors:
                agg.append([0.0] * dim)
                continue
            acc = [0.0] * dim
            for src_id, weight in neighbors:
                src_vec = hidden[idx_by_id[src_id]]
                for d in range(dim):
                    acc[d] += src_vec[d] * weight
            inv_n = 1.0 / len(neighbors)
            agg.append([val * inv_n for val in acc])
        return agg

    def forward_with_cache(
        self,
        node_ids: Sequence[str],
        features: Sequence[Sequence[float]],
        incoming: Dict[str, List[Tuple[str, float]]],
    ) -> Tuple[List[float], Dict[str, Any]]:
        """Execute 2-layer GraphSAGE forward message-passing returning per-node delay predictions."""
        m1 = self._aggregate_neighbors(node_ids, features, incoming, self.in_dim)
        z1: List[List[float]] = []
        h1: List[List[float]] = []
        for x_v, m_v in zip(features, m1):
            row_z = [
                _dot(self.w_self_1[k], x_v) + _dot(self.w_neigh_1[k], m_v) + self.b_1[k]
                for k in range(self.hidden_dim)
            ]
            z1.append(row_z)
            h1.append([max(0.0, val) for val in row_z])

        m2 = self._aggregate_neighbors(node_ids, h1, incoming, self.hidden_dim)
        z2: List[List[float]] = []
        h2: List[List[float]] = []
        preds: List[float] = []
        for h_v, m_v in zip(h1, m2):
            row_z = [
                _dot(self.w_self_2[k], h_v) + _dot(self.w_neigh_2[k], m_v) + self.b_2[k]
                for k in range(self.hidden_dim)
            ]
            row_h = [max(0.0, val) for val in row_z]
            z2.append(row_z)
            h2.append(row_h)
            preds.append(max(0.0, _dot(self.w_out, row_h) + self.b_out))

        return preds, {"m1": m1, "z1": z1, "h1": h1, "m2": m2, "z2": z2, "h2": h2}

    def predict(
        self,
        nodes: Sequence[SupplyChainNode],
        edges: Sequence[ShippingRouteEdge],
        epicenter_node_id: Optional[str] = None,
        severity: DisruptionSeverity = DisruptionSeverity.HIGH,
    ) -> Dict[str, float]:
        """Predict downstream delay days for each node in the graph."""
        node_ids, features, incoming = extract_graph_feature_matrix(
            nodes,
            edges,
            epicenter_node_id=epicenter_node_id,
            severity=severity,
        )
        preds, _ = self.forward_with_cache(node_ids, features, incoming)
        return {nid: round(val, 2) for nid, val in zip(node_ids, preds)}

    def fit(
        self,
        samples: Sequence[Tuple[List[str], List[List[float]], Dict[str, List[Tuple[str, float]]], List[float]]],
        epochs: int = 80,
        lr: float = 0.008,
    ) -> Dict[str, float]:
        """Train GraphSAGE node-regression parameters using backpropagation over graph samples."""
        if not samples:
            raise ValueError("Training samples cannot be empty.")

        split_idx = max(1, int(len(samples) * 0.8))
        train_samples = samples[:split_idx]
        val_samples = samples[split_idx:] or train_samples

        last_mse = 0.0
        for _ in range(epochs):
            epoch_sq_err = 0.0
            epoch_nodes = 0
            for node_ids, features, incoming, targets in train_samples:
                preds, cache = self.forward_with_cache(node_ids, features, incoming)
                n_nodes = len(node_ids) or 1
                inv_n = 2.0 / n_nodes

                d_h2: List[List[float]] = []
                for idx, (pred, target) in enumerate(zip(preds, targets)):
                    err = pred - target
                    epoch_sq_err += err * err
                    epoch_nodes += 1
                    d_pred = inv_n * err
                    self.b_out -= lr * _clip(d_pred)
                    h2_v = cache["h2"][idx]
                    d_h2.append([d_pred * self.w_out[k] for k in range(self.hidden_dim)])
                    for k in range(self.hidden_dim):
                        self.w_out[k] -= lr * _clip(d_pred * h2_v[k])

                # Backpropagate through Layer 2 into Layer 1
                d_h1 = [[0.0] * self.hidden_dim for _ in range(len(node_ids))]
                d_m2 = [[0.0] * self.hidden_dim for _ in range(len(node_ids))]
                for i in range(len(node_ids)):
                    h1_v = cache["h1"][i]
                    m2_v = cache["m2"][i]
                    for k in range(self.hidden_dim):
                        if cache["z2"][i][k] <= 0.0:
                            continue
                        grad_z2 = d_h2[i][k]
                        self.b_2[k] -= lr * _clip(grad_z2)
                        for j in range(self.hidden_dim):
                            w_s = self.w_self_2[k][j]
                            w_n = self.w_neigh_2[k][j]
                            d_h1[i][j] += grad_z2 * w_s
                            d_m2[i][j] += grad_z2 * w_n
                            self.w_self_2[k][j] -= lr * _clip(grad_z2 * h1_v[j])
                            self.w_neigh_2[k][j] -= lr * _clip(grad_z2 * m2_v[j])

                # Backpropagate neighbor aggregation to source h1
                idx_by_id = {nid: idx for idx, nid in enumerate(node_ids)}
                for i, nid in enumerate(node_ids):
                    neighbors = incoming.get(nid, [])
                    if not neighbors:
                        continue
                    inv_deg = 1.0 / len(neighbors)
                    for src_id, weight in neighbors:
                        src_idx = idx_by_id[src_id]
                        for j in range(self.hidden_dim):
                            d_h1[src_idx][j] += d_m2[i][j] * weight * inv_deg

                # Layer 1 parameter update
                for i in range(len(node_ids)):
                    x_v = features[i]
                    m1_v = cache["m1"][i]
                    for k in range(self.hidden_dim):
                        if cache["z1"][i][k] <= 0.0:
                            continue
                        grad_z1 = d_h1[i][k]
                        self.b_1[k] -= lr * _clip(grad_z1)
                        for j in range(self.in_dim):
                            self.w_self_1[k][j] -= lr * _clip(grad_z1 * x_v[j])
                            self.w_neigh_1[k][j] -= lr * _clip(grad_z1 * m1_v[j])

            last_mse = epoch_sq_err / max(1, epoch_nodes)

        # Validation evaluation
        val_errors: List[float] = []
        val_targets: List[float] = []
        for node_ids, features, incoming, targets in val_samples:
            preds, _ = self.forward_with_cache(node_ids, features, incoming)
            for p, t in zip(preds, targets):
                val_errors.append(p - t)
                val_targets.append(t)

        n_val = max(1, len(val_errors))
        mae = sum(abs(e) for e in val_errors) / n_val
        rmse = math.sqrt(sum(e * e for e in val_errors) / n_val)
        mean_y = sum(val_targets) / n_val
        ss_tot = sum((t - mean_y) ** 2 for t in val_targets) or 1e-6
        ss_res = sum(e * e for e in val_errors)
        r2 = max(0.0, min(1.0, 1.0 - (ss_res / ss_tot)))

        metrics = {
            "final_train_mse": round(last_mse, 4),
            "val_mae_days": round(mae, 3),
            "val_rmse_days": round(rmse, 3),
            "r2_score": round(r2, 4),
        }
        self.metadata.update({
            **metrics,
            "epochs": epochs,
            "sample_count": len(samples),
            "trained_at": datetime.now(timezone.utc).isoformat(),
        })
        return metrics

    def save(self, path: Path | str) -> Path:
        """Persist trained weights and calibration metrics cleanly as JSON checkpoint."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "format_version": "atmograph-gnn-sage-v1",
            "metadata": self.metadata,
            "weights": {
                "w_self_1": self.w_self_1,
                "w_neigh_1": self.w_neigh_1,
                "b_1": self.b_1,
                "w_self_2": self.w_self_2,
                "w_neigh_2": self.w_neigh_2,
                "b_2": self.b_2,
                "w_out": self.w_out,
                "b_out": self.b_out,
            },
        }
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: Path | str) -> "GraphSAGERippleRegressor":
        """Restore trained GraphSAGE weights from checkpoint."""
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        meta = raw.get("metadata", {})
        weights = raw["weights"]
        model = cls(
            in_dim=int(meta.get("in_dim", len(FEATURE_NAMES))),
            hidden_dim=int(meta.get("hidden_dim", 8)),
        )
        model.w_self_1 = weights["w_self_1"]
        model.w_neigh_1 = weights["w_neigh_1"]
        model.b_1 = weights["b_1"]
        model.w_self_2 = weights["w_self_2"]
        model.w_neigh_2 = weights["w_neigh_2"]
        model.b_2 = weights["b_2"]
        model.w_out = weights["w_out"]
        model.b_out = float(weights["b_out"])
        model.metadata = meta
        return model


def build_training_scenarios(
    nodes: Sequence[SupplyChainNode],
    edges: Sequence[ShippingRouteEdge],
) -> List[Tuple[List[str], List[List[float]], Dict[str, List[Tuple[str, float]]], List[float]]]:
    """Generate diverse upstream-shock scenario samples for supervised node regression."""
    scenarios = []
    severities = (
        DisruptionSeverity.LOW,
        DisruptionSeverity.MEDIUM,
        DisruptionSeverity.HIGH,
        DisruptionSeverity.CRITICAL,
    )
    for node in nodes:
        for sev in severities:
            mutated_nodes = [n.model_copy(deep=True) for n in nodes]
            for mn in mutated_nodes:
                if mn.id == node.id:
                    mn.status = NodeStatus.DISRUPTED
                    mn.risk_level = RiskLevel.CRITICAL if sev == DisruptionSeverity.CRITICAL else RiskLevel.HIGH
            node_ids, features, incoming = extract_graph_feature_matrix(
                mutated_nodes,
                edges,
                epicenter_node_id=node.id,
                severity=sev,
            )
            targets = _compute_reference_delay_targets(node_ids, features, incoming)
            scenarios.append((node_ids, features, incoming, targets))
    return scenarios


def train_and_save_gnn_model(
    nodes: Sequence[SupplyChainNode],
    edges: Sequence[ShippingRouteEdge],
    output_path: Path | str = "models/gnn_ripple_predictor.pt",
    epochs: int = 80,
) -> Tuple[GraphSAGERippleRegressor, TrainingReport]:
    """Train the 2-layer GraphSAGE ripple regressor on topology scenarios and persist weights."""
    samples = build_training_scenarios(nodes, edges)
    model = GraphSAGERippleRegressor()
    metrics = model.fit(samples=samples, epochs=epochs, lr=0.008)
    saved_path = model.save(output_path)

    report = TrainingReport(
        epochs=epochs,
        sample_count=len(samples),
        final_train_mse=metrics["final_train_mse"],
        val_mae_days=metrics["val_mae_days"],
        val_rmse_days=metrics["val_rmse_days"],
        r2_score=metrics["r2_score"],
        checkpoint_path=str(saved_path),
        trained_at=model.metadata["trained_at"],
    )
    logger.info(
        f"Trained GraphSAGE model saved to {saved_path} (MAE={report.val_mae_days}d, R2={report.r2_score})"
    )
    return model, report
