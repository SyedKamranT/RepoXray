import io
import zipfile

from fastapi.testclient import TestClient

from app import main


def test_full_run(tmp_path, monkeypatch):
    monkeypatch.delenv("REPOXRAY_DB", raising=False)
    monkeypatch.setattr(main.cfg, "MOCK", True)
    monkeypatch.setattr(main.cfg, "KEY", "")
    monkeypatch.setattr(main, "store", main.Store(tmp_path))
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        z.writestr("main.py", "try:\n    example()\nexcept:\n    pass\n# TODO: test\n")
    with TestClient(main.app) as c:
        resp = c.post(
            "/api/audits/start",
            files={"file": ("app.zip", raw.getvalue())},
            headers={"X-SubQ-API-Key": "test-secret"},
        )
        rid = resp.json()["run_id"]
        stream = c.get(f"/api/audits/{rid}/stream")
        assert stream.headers["content-encoding"] == "identity"
        assert "no-transform" in stream.headers["cache-control"]
        s = stream.text
        assert "progress_snapshot" in s
        assert "audit_completed" in s and "finding_calibrated" in s
        url = "/api/runs/" + rid
        run = c.get(url).json()
        progress = c.get(f"/api/audits/{rid}/progress").json()
        assert progress == run["progress"]
        assert len(progress["stages"]) == 7
        assert all(stage["status"] == "done" for stage in progress["stages"].values())
        assert progress["counts"]["calibrated"] == len(run["findings"])
        assert progress["logs"][-1]["message"] == "Audit complete."
        assert "example()" not in str(progress)
        assert c.post(f"/api/audits/{rid}/cancel").json()["status"] == "completed"
        assert "test-secret" not in str(run)
        assert run["findings"][0]["evidence_verified"]
        assert c.get(url + "/export/sarif").json()["version"] == "2.1.0"
        assert "--- a/main.py" in c.get(url + "/export/patch").text
        assert "RepoXray" in c.get(url + "/export/markdown").text
        a = url + "/findings/RX-01/investigate"
        b = url + "/findings/RX-02/investigate"
        parent = c.post(a, json={"prompt": "Explain"}).json()["response_id"]
        q = {"prompt": "Comment", "parent_response_id": parent}
        assert c.post(b, json=q).status_code == 409
        assert c.post(a, json=q).status_code == 200
        assert len(c.get(a).json()) == 2
        c.cookies.clear()
        assert c.get(url).status_code == 404
        assert c.get(f"/api/audits/{rid}/progress").status_code == 404
        assert c.get(f"/api/audits/{rid}/stream").status_code == 404
        assert c.post(f"/api/audits/{rid}/cancel").status_code == 404
    assert b"test-secret" not in (tmp_path / "runs.sqlite").read_bytes()
