from __future__ import annotations

import io
import sys
from urllib.error import HTTPError

import pytest

from scripts import trigger_e2e


def test_dispatch_payload(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[tuple] = []
    monkeypatch.setattr(trigger_e2e, "load_token", lambda: "test-token")
    monkeypatch.setattr(trigger_e2e, "api", lambda method, path, token, payload=None: calls.append((method, path, token, payload)) or (204, {}))
    monkeypatch.setattr(sys, "argv", ["trigger_e2e.py", "--ref", "feature", "--repo", "o/r"])

    trigger_e2e.main()

    assert calls == [
        (
            "POST",
            "/repos/o/r/actions/workflows/e2e.yml/dispatches",
            "test-token",
            {"ref": "feature", "inputs": {"run_e2e": "true"}},
        )
    ]
    assert "E2E dispatched" in capsys.readouterr().out


def test_dispatch_skip(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict] = []
    monkeypatch.setattr(trigger_e2e, "load_token", lambda: "test-token")
    monkeypatch.setattr(
        trigger_e2e,
        "api",
        lambda method, path, token, payload=None: calls.append(payload) or (204, {}),
    )
    monkeypatch.setattr(sys, "argv", ["trigger_e2e.py", "--ref", "feature", "--skip"])

    trigger_e2e.main()

    assert calls[0]["inputs"] == {"run_e2e": "false"}


def test_missing_token_error_includes_fix(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    with pytest.raises(SystemExit) as exc:
        trigger_e2e.load_token()
    message = str(exc.value)
    assert "GITHUB_TOKEN" in message
    assert "Fix:" in message


def test_api_permission_error_includes_fix(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_req, **_kwargs):
        raise HTTPError("https://api.github.com", 403, "Forbidden", {}, io.BytesIO(b"{}"))

    monkeypatch.setattr(trigger_e2e, "urlopen", fail)
    with pytest.raises(SystemExit) as exc:
        trigger_e2e.api("POST", "/repos/o/r/dispatches", "bad-token", {})
    message = str(exc.value)
    assert "403" in message
    assert "Fix:" in message
    assert "Actions: Read and write" in message
