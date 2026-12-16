import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("RADIOFED_NO_PRETRAINED", "1")
os.environ.setdefault("FLWR_TELEMETRY_ENABLED", "0")


@pytest.fixture(scope="session")
def tiny_data(tmp_path_factory):
    """A tiny SYNTHETIC dataset partitioned into node volumes."""
    from ml.data.adapters import NIHAdapter
    from ml.data.partition import PartitionConfig, partition
    from ml.data.synthetic import generate

    root = tmp_path_factory.mktemp("data")
    raw = generate(root / "raw", n_images=240, seed=3, size=96)
    df = NIHAdapter(raw).load()
    summary = partition(df, root / "nodes", PartitionConfig(seed=1))
    (root / "nodes" / "research-institute" / "manifests" / "bbox.csv").write_text(
        (raw / "BBox_List_2017.csv").read_text())
    return {"raw": raw, "nodes": root / "nodes", "df": df, "summary": summary}
