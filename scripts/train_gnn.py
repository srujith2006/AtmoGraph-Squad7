"""CLI training script generating the serialized GraphSAGE GNN checkpoint."""

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.api.routes.graph import _generate_default_edges, _generate_default_nodes  # noqa: E402
from src.core.config import get_settings  # noqa: E402
from src.ml.gnn_trainer import train_and_save_gnn_model  # noqa: E402


def main() -> int:
    settings = get_settings()
    nodes = _generate_default_nodes()
    edges = _generate_default_edges()
    _, report = train_and_save_gnn_model(
        nodes=nodes,
        edges=edges,
        output_path=settings.gnn_model_path,
        epochs=90,
    )
    print("=== AtmoGraph GraphSAGE Training Complete ===")
    print(f"Checkpoint : {report.checkpoint_path}")
    print(f"Scenarios  : {report.sample_count} ({report.epochs} epochs)")
    print(f"Train MSE  : {report.final_train_mse}")
    print(f"Val MAE    : {report.val_mae_days} days")
    print(f"Val RMSE   : {report.val_rmse_days} days")
    print(f"R2 Score   : {report.r2_score}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
