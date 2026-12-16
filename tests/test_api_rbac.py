"""API-level RBAC and isolation tests against real running services."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _wait(url: str, timeout: float = 90) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"service at {url} did not start")


@pytest.fixture(scope="module")
def network(tiny_data, tmp_path_factory):
    runs = tmp_path_factory.mktemp("runs")
    env = {**os.environ, "PYTHONPATH": str(ROOT), "RADIOFED_NO_PRETRAINED": "1", "FLWR_TELEMETRY_ENABLED": "0"}
    agg_port, fl_port = _port(), _port()
    keys = {"hospital-a": "rfk_test_a_key", "hospital-b": "rfk_test_b_key", "research-institute": "rfk_test_r_key"}
    procs = [subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "services.aggregator.app.main:app", "--port", str(agg_port)],
        env={**env, "RADIOFED_DATA_DIR": str(runs / "agg"), "RADIOFED_JWT_SECRET": "test-secret-aggregator-123",
             "RADIOFED_NODE_KEYS": ",".join(f"{k}={v}" for k, v in keys.items()),
             "RADIOFED_FL_ADDRESS": f"127.0.0.1:{fl_port}", "RADIOFED_ARTIFACTS_DIR": str(runs / "none")},
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)]
    _wait(f"http://127.0.0.1:{agg_port}/health")
    ports = {}
    for nid, kind in (("hospital-a", "hospital"), ("hospital-b", "hospital"), ("research-institute", "research")):
        ports[nid] = _port()
        procs.append(subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "services.node.app.main:app", "--port", str(ports[nid])],
            env={**env, "RADIOFED_NODE_ID": nid, "RADIOFED_NODE_KIND": kind, "RADIOFED_DISPLAY_NAME": nid,
                 "RADIOFED_DATA_DIR": str(tiny_data["nodes"] / nid), "RADIOFED_STATE_DIR": str(runs / nid),
                 "RADIOFED_JWT_SECRET": f"test-secret-{nid}-123456", "RADIOFED_NODE_API_KEY": keys[nid],
                 "RADIOFED_AGGREGATOR_URL": f"http://127.0.0.1:{agg_port}", "RADIOFED_IMAGE_SIZE": "64",
                 "RADIOFED_HEARTBEAT_S": "1", "RADIOFED_WORKLIST_SIZE": "6"},
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    try:
        for p in ports.values():
            _wait(f"http://127.0.0.1:{p}/health")
        urls = {"aggregator": f"http://127.0.0.1:{agg_port}", **{k: f"http://127.0.0.1:{v}" for k, v in ports.items()}}
        t0 = time.time()
        while time.time() - t0 < 60 and httpx.get(urls["hospital-a"] + "/health").json()["model_version"] == "none":
            time.sleep(1)
        yield urls
    finally:
        for p in procs:
            p.terminate()


def login(url, user, pw):
    r = httpx.post(f"{url}/api/auth/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_unauthenticated_rejected(network):
    assert httpx.get(network["hospital-a"] + "/api/studies").status_code == 401
    assert httpx.get(network["aggregator"] + "/api/nodes").status_code == 401


def test_wrong_password(network):
    r = httpx.post(network["hospital-a"] + "/api/auth/login", json={"username": "doctor.a", "password": "nope"})
    assert r.status_code == 401


def test_doctor_a_cannot_reach_hospital_b_or_admin(network):
    h = login(network["hospital-a"], "doctor.a", "demo-pass")
    assert httpx.get(network["hospital-a"] + "/api/studies", headers=h).status_code == 200
    # Hospital A token is not valid at Hospital B (different issuer + secret)
    assert httpx.get(network["hospital-b"] + "/api/studies", headers=h).status_code == 401
    # nor at the aggregator's admin endpoints
    for path in ("/api/nodes", "/api/registry", "/api/training/status", "/api/audit"):
        assert httpx.get(network["aggregator"] + path, headers=h).status_code == 401
    # and not the hospital admin endpoints of its own node
    for path in ("/api/admin/outbound", "/api/admin/privacy", "/api/admin/outliers", "/api/admin/audit"):
        assert httpx.get(network["hospital-a"] + path, headers=h).status_code == 403
    assert httpx.post(network["hospital-a"] + "/api/admin/participation", headers=h,
                      json={"approved": False}).status_code == 403


def test_doctor_b_cannot_open_hospital_a_study(network):
    ha = login(network["hospital-a"], "doctor.a", "demo-pass")
    sid = httpx.get(network["hospital-a"] + "/api/studies", headers=ha).json()["studies"][0]["id"]
    hb = login(network["hospital-b"], "doctor.b", "demo-pass")
    assert httpx.get(f"{network['hospital-a']}/api/studies/{sid}", headers=hb).status_code == 401
    assert httpx.get(f"{network['hospital-b']}/api/studies/{sid}", headers=hb).status_code == 404


def test_hospital_admin_cannot_sign_off_or_train(network):
    h = login(network["hospital-a"], "admin.a", "demo-pass")
    sid = httpx.get(network["hospital-a"] + "/api/studies", headers=h).json()["studies"][0]["id"]
    r = httpx.post(f"{network['hospital-a']}/api/studies/{sid}/signoff", headers=h,
                   json={"final_findings": [], "impression": "x"})
    assert r.status_code == 403
    assert httpx.post(network["aggregator"] + "/api/training/start", headers=h, json={}).status_code == 401


def test_researcher_has_no_clinical_access(network):
    h = login(network["research-institute"], "researcher", "demo-pass")
    assert httpx.get(network["research-institute"] + "/api/studies", headers=h).status_code == 403
    assert httpx.get(network["hospital-a"] + "/api/studies", headers=h).status_code == 401


def test_doctor_flow_and_node_isolation(network):
    h = login(network["hospital-a"], "doctor.a", "demo-pass")
    st = httpx.get(network["hospital-a"] + "/api/studies", headers=h).json()["studies"][0]
    full = httpx.get(f"{network['hospital-a']}/api/studies/{st['id']}", headers=h, timeout=60).json()
    assert full["ai"] and len(full["ai"]["findings"]) == 14
    lab = full["ai"]["findings"][0]["label"]
    r = httpx.post(f"{network['hospital-a']}/api/studies/{st['id']}/corrections", headers=h,
                   json={"items": [{"label": lab, "verdict": "disagree", "note": "test"}]})
    assert r.status_code == 200 and "next round" in r.json()["message"]
    r = httpx.post(f"{network['hospital-a']}/api/studies/{st['id']}/signoff", headers=h,
                   json={"final_findings": ["Effusion"], "impression": "Signed."})
    assert r.status_code == 200
    assert r.json()["report"]["ai_version"]
    assert httpx.post(f"{network['hospital-a']}/api/studies/{st['id']}/signoff", headers=h,
                      json={"final_findings": [], "impression": "again"}).status_code == 409


def test_platform_admin_and_node_keys(network):
    h = login(network["aggregator"], "admin", "admin-demo-pass")
    nodes = httpx.get(network["aggregator"] + "/api/nodes", headers=h).json()
    assert {n["id"] for n in nodes} >= {"hospital-a", "hospital-b", "research-institute"}
    assert "dataset_count" in nodes[0]["status"] or nodes[0]["status"] == {}
    # forged node key is rejected
    r = httpx.post(network["aggregator"] + "/api/node/heartbeat", json={"node_id": "hospital-a"},
                   headers={"X-Node-Id": "hospital-a", "X-Node-Key": "forged"})
    assert r.status_code == 401
    # heartbeat carrying an identifier-like payload is refused by the guard
    r = httpx.post(network["aggregator"] + "/api/node/heartbeat", json={"patient_id": "SYNTHETIC-000001"},
                   headers={"X-Node-Id": "hospital-a", "X-Node-Key": "rfk_test_a_key"})
    assert r.status_code == 422
    # only the research node may post evaluation reports
    r = httpx.post(network["aggregator"] + "/api/node/report", json={"version": "v0-init", "kind": "global_test", "metrics": {}},
                   headers={"X-Node-Id": "hospital-a", "X-Node-Key": "rfk_test_a_key"})
    assert r.status_code == 403
    audit = httpx.get(network["aggregator"] + "/api/audit", headers=h).json()
    assert audit["chain_valid"] is True
