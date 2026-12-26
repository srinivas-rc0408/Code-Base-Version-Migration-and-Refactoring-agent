"""``MRA_PRIVACY=local-only`` beats any key in ``.env``, at every entry point to a model.

Each test loads a fake key from a real ``.env`` file and configures remote providers only. A
provider call or a connection to a non-local address fails the test, whatever the code does next.
"""

from __future__ import annotations

import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from dotenv import load_dotenv

from mra import cli
from mra.benchmark import edge, runner
from mra.models import PrivacyError, Router, live_ready, load_roles
from mra.models.providers import AnthropicProvider, OpenAICompatibleProvider
from tests.hunt.conftest import TIER_A, bug, needs_docker

ROLES = ("edit", "recover", "summarize", "classify")


@pytest.fixture(params=["openai-compatible", "anthropic"])
def outbound(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    """Remote-only config, fake key from .env, local-only set. Returns every outbound attempt."""
    monkeypatch.setenv("HUNT_FAKE_KEY", "")  # registers the name, so teardown removes the key
    (tmp_path / ".env").write_text("HUNT_FAKE_KEY=sk-fake-from-dotenv\n")
    load_dotenv(tmp_path / ".env", override=True)
    config = tmp_path / "mra.toml"
    config.write_text(
        f'[providers.remote]\nprovider = "{request.param}"\nmodel = "m"\n'
        'base_url = "https://api.example.com/v1"\napi_key_env = "HUNT_FAKE_KEY"\n[roles]\n'
        + "".join(f'{role} = ["remote"]\n' for role in ROLES)
    )
    monkeypatch.setenv("MRA_CONFIG", str(config))
    monkeypatch.setenv("MRA_PRIVACY", "local-only")
    attempts: list[str] = []

    def call(self: Any, *args: Any, **kwargs: Any) -> Any:
        attempts.append(f"provider call: {self.name}")
        raise AssertionError("a remote provider was called under local-only")

    connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> Any:
        if self.family != socket.AF_UNIX and address[0] not in ("127.0.0.1", "::1"):
            attempts.append(f"connect: {address}")
            raise AssertionError("a remote connection was opened under local-only")
        return connect(self, address)

    for provider in (OpenAICompatibleProvider, AnthropicProvider):
        monkeypatch.setattr(provider, "complete", call)
    monkeypatch.setattr(socket.socket, "connect", guarded)
    return attempts


def test_the_fake_key_would_be_used_without_local_only(
    outbound: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Control: the setup is live-capable, so a pass below is due to local-only."""
    monkeypatch.delenv("MRA_PRIVACY")
    assert live_ready()
    with pytest.raises(Exception, match="a remote provider was called"):
        Router().complete("recover", "s", "p")
    assert outbound


def test_router_and_providers_check(outbound: list[str], capsys: pytest.CaptureFixture) -> None:
    with pytest.raises(PrivacyError):
        Router()
    assert cli.main(["providers", "check"]) == 0
    assert "BLOCKED" in capsys.readouterr().out
    assert outbound == []


@needs_docker
@pytest.mark.parametrize("flags", [[], ["--llm"]], ids=["deterministic", "llm"])
def test_mra_run(outbound: list[str], tmp_path: Path, flags: list[str]) -> None:
    task = str(TIER_A / "task01_datetime")
    code = cli.main(["run", "--task-dir", task, "--runs-dir", str(tmp_path / "runs"), *flags])
    assert code == (2 if flags else 0)
    if flags:
        (report,) = (tmp_path / "runs").glob("*/report.json")
        assert "PrivacyError: MRA_PRIVACY=local-only" in report.read_text()
    assert outbound == []


@bug("BUG-21", "live_ready() ignores local-only, so the benchmark starts live rows and aborts")
def test_benchmark_skips_live_rows(outbound: list[str], tmp_path: Path) -> None:
    live = [c for c in runner.CONFIGS if c.requires_key]
    results = runner.run_matrix(
        ["task01_datetime"], live, repeats=1, corpus=TIER_A, out_dir=tmp_path, baselines=False
    )
    assert results["rows"] == [] and len(results["skipped"]) == len(live)
    assert outbound == []


@bug("BUG-21", "live_model() accepts a remote provider under local-only")
def test_edge_runner_live_mode(outbound: list[str], tmp_path: Path) -> None:
    """--live refuses to start; the default (fake or codemod corrector) never reads mra.toml."""
    with pytest.raises(PrivacyError):
        edge.run_suite(runs_dir=tmp_path, only=["cross_module_recovery"], live=True, workers=1)
    assert outbound == []


def test_only_the_router_and_providers_check_call_a_provider() -> None:
    """A new entry point that bypasses the router's privacy check must add itself above."""
    src = Path(cli.__file__).parent
    callers = {
        str(path.relative_to(src))
        for path in src.rglob("*.py")
        if re.search(r"provider\.complete\(", path.read_text())
    }
    assert callers == {"cli.py", "models/router.py"}


def _listen(seen: list[str], name: str, redirect: str = "") -> str:
    """A loopback server that records each POST under ``name``; returns its base URL."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            seen.append(name)
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(307 if redirect else 400)
            if redirect:
                self.send_header("Location", redirect)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args: Any) -> None: ...

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"


@bug("BUG-22", "calls to a local provider follow HTTP_PROXY and redirects off the machine")
@pytest.mark.parametrize("kind", ["openai-compatible", "anthropic"])
@pytest.mark.parametrize("route", ["proxy", "redirect"])
def test_a_local_call_goes_only_to_the_local_server(
    monkeypatch: pytest.MonkeyPatch, kind: str, route: str
) -> None:
    seen: list[str] = []
    elsewhere = _listen(seen, "elsewhere")
    local = _listen(seen, "local", redirect=f"{elsewhere}/v1" if route == "redirect" else "")
    monkeypatch.setenv("MRA_PRIVACY", "local-only")
    monkeypatch.setenv("HUNT_FAKE_KEY", "sk-fake")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, elsewhere if route == "proxy" else "")
    entry = {"provider": kind, "model": "m", "base_url": local, "api_key_env": "HUNT_FAKE_KEY"}
    router = Router(roles=load_roles({"providers": {"l": entry}, "roles": {"recover": ["l"]}}))
    with pytest.raises(Exception, match="recover"):  # the stub never gives a valid reply
        router.complete("recover", "s", "code that must stay on this machine")
    assert seen == ["local"]
