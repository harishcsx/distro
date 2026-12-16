"""Patient-level split, global test isolation, adapters, DICOM PHI stripping."""

import io

import numpy as np
import pandas as pd
import pytest

from ml.data.partition import CLIENT_NODES, HOSPITALS, RESEARCH, load_manifest
from ml.labels import LABELS, encode


def _all_manifests(nodes):
    out = {}
    for node in CLIENT_NODES:
        for p in (nodes / node / "manifests").glob("*.csv"):
            if p.stem == "bbox":
                continue
            out[(node, p.stem)] = pd.read_csv(p)
    return out


def test_no_patient_in_two_splits(tiny_data):
    seen: dict[str, tuple] = {}
    for key, df in _all_manifests(tiny_data["nodes"]).items():
        for pid in df["patient_id"].unique():
            assert pid not in seen, f"patient {pid} in {seen.get(pid)} and {key}"
            seen[pid] = key
    assert len(seen) == tiny_data["df"]["patient_id"].nunique()


def test_global_test_only_at_research_and_never_trained(tiny_data):
    mans = _all_manifests(tiny_data["nodes"])
    test_pids = set(mans[(RESEARCH, "global_test")]["patient_id"])
    assert test_pids
    for (node, split), df in mans.items():
        if split == "global_test":
            assert node == RESEARCH
            continue
        assert not test_pids & set(df["patient_id"]), f"global test leaked into {node}/{split}"
    for h in HOSPITALS:
        assert not (tiny_data["nodes"] / h / "manifests" / "global_test.csv").exists()


def test_each_node_has_own_images(tiny_data):
    nodes = tiny_data["nodes"]
    for node in CLIENT_NODES:
        df = load_manifest(nodes / node, "train")
        for p in df["image_path"]:
            assert p.startswith(str(nodes / node)), "manifest points outside the node volume"


def test_partition_is_non_iid_with_sizes(tiny_data):
    s = tiny_data["summary"]["nodes"]
    sizes = [sum(v["images"] for v in s[h].values()) for h in HOSPITALS]
    assert sizes[0] > sizes[2], "hospital-a should be larger than hospital-c"


def test_label_encoding():
    v = encode("Effusion|Pneumothorax")
    assert sum(v) == 2 and v[LABELS.index("Effusion")] == 1
    assert sum(encode("No Finding")) == 0


def _make_dicom(photometric="MONOCHROME2"):
    pydicom = pytest.importorskip("pydicom")
    from pydicom.dataset import FileDataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, generate_uid

    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.1"
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset("x.dcm", {}, file_meta=meta, preamble=b"\0" * 128)
    ds.PatientName = "Doe^Jane"
    ds.PatientID = "MRN-123456"
    ds.PatientBirthDate = "19700101"
    ds.InstitutionName = "General Hospital"
    ds.Modality = "DX"
    ds.ViewPosition = "PA"
    arr = np.tile(np.linspace(0, 4000, 64, dtype=np.uint16), (64, 1))
    ds.Rows, ds.Columns = arr.shape
    ds.BitsAllocated, ds.BitsStored, ds.HighBit = 16, 12, 11
    ds.SamplesPerPixel, ds.PixelRepresentation = 1, 0
    ds.PhotometricInterpretation = photometric
    ds.PixelData = arr.tobytes()
    buf = io.BytesIO()
    pydicom.dcmwrite(buf, ds, enforce_file_format=True)
    return buf.getvalue()


def test_dicom_phi_stripped():
    from ml.data.dicom import PHI_TAGS, is_dicom, read_dicom

    data = _make_dicom()
    assert is_dicom(data)
    img, meta = read_dicom(data)
    assert img.dtype == np.uint8 and img.shape == (64, 64)
    for tag in PHI_TAGS:
        assert tag not in meta
    flat = str(meta)
    assert "Doe" not in flat and "MRN-123456" not in flat and "General Hospital" not in flat
    assert meta["ViewPosition"] == "PA"


def test_dicom_monochrome1_inverted():
    from ml.data.dicom import read_dicom

    a, _ = read_dicom(_make_dicom("MONOCHROME2"))
    b, _ = read_dicom(_make_dicom("MONOCHROME1"))
    assert a[:, -1].mean() > a[:, 0].mean()
    assert b[:, -1].mean() < b[:, 0].mean()


def test_bad_dicom_raises():
    from ml.data.dicom import read_dicom

    with pytest.raises(ValueError):
        read_dicom(b"\0" * 128 + b"DICM" + b"garbage")


def test_psi_corrected_is_quiet_on_same_distribution_and_loud_on_shift():
    import numpy as np

    from ml.monitoring.drift import psi, psi_corrected

    rng = np.random.default_rng(0)
    ref = rng.normal(0.5, 0.1, 400)
    same = rng.normal(0.5, 0.1, 30)
    shifted = rng.normal(0.75, 0.1, 30)
    assert psi(ref, same) > 0.1  # the raw statistic is noisy at n=30
    assert psi_corrected(ref, same) < 0.1
    assert psi_corrected(ref, shifted) > 0.25
