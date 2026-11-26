import hashlib
import io
import json
import runpy
import sys

import pytest

from bench.machine import ROOT


@pytest.fixture
def release(tmp_path):
    model = tmp_path / "model.keras"
    model.write_bytes(b"local model bytes")
    digest = hashlib.sha256(model.read_bytes()).hexdigest()
    sidecar = {
        "variant": "gap",
        "model_file": model.name,
        "file_bytes": model.stat().st_size,
        "sha256": digest,
        "model_version": f"gap-{digest[:12]}",
    }
    (tmp_path / "sidecar.json").write_text(json.dumps(sidecar), encoding="utf-8")
    return tmp_path, sidecar["model_version"]


def test_deployment_plan_checks_the_release_without_using_aws(release, monkeypatch, capsys):
    directory, version = release
    script = ROOT / "infra/aws/deploy.py"
    monkeypatch.setattr(sys, "argv", [str(script), "--plan", "--model-dir", str(directory)])
    deploy = runpy.run_path(str(script))["main"]
    monkeypatch.setitem(deploy.__globals__, "aws", lambda *_: pytest.fail("An offline plan called AWS"))
    monkeypatch.setitem(deploy.__globals__, "run", lambda *_: pytest.fail("An offline plan ran a subprocess"))
    deploy()
    assert f"prefix models/{version}/" in capsys.readouterr().out
    (directory / "model.keras").write_bytes(b"unexpected replacement")
    with pytest.raises(ValueError, match="size or SHA-256"):
        deploy()


def test_deployment_waits_for_the_new_model_even_when_the_old_one_is_healthy(monkeypatch):
    wait = runpy.run_path(str(ROOT / "infra/aws/deploy.py"))["wait_until_healthy"]
    replies = iter(["gap-old", "gap-current"])
    seen = []

    def get_health(url, **_):
        assert url == "https://api.example/health"
        version = next(replies)
        seen.append(version)
        response = io.BytesIO(json.dumps({"status": "ok", "model_version": version}).encode())
        response.status = 200
        return response

    monkeypatch.setattr("urllib.request.urlopen", get_health)
    monkeypatch.setattr("time.sleep", lambda _: None)
    assert wait("api.example", timeout_s=1, expected_version="gap-current") == "https://api.example"
    assert seen == ["gap-old", "gap-current"]
