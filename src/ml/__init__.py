"""Machine learning modules for AtmoGraph Graph Neural Network ripple prediction."""

from src.ml.gnn_trainer import (
    FEATURE_NAMES,
    GraphSAGERippleRegressor,
    TrainingReport,
    extract_graph_feature_matrix,
    train_and_save_gnn_model,
)
from src.ml.text_extractor import (
    ExtractedTextSignals,
    extract_signals_from_unstructured_text,
)

__all__ = [
    "FEATURE_NAMES",
    "ExtractedTextSignals",
    "GraphSAGERippleRegressor",
    "TrainingReport",
    "extract_graph_feature_matrix",
    "extract_signals_from_unstructured_text",
    "train_and_save_gnn_model",
]
