"""run() wiring (real subprocess, test ports), the healthcheck and the new CLI commands."""
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from app import cli, healthcheck
from app.auth import AdminAccount
from app.config import Config
from app.settings import SettingsStore

ROOT = Path(__file__).resolve().parent.parent


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(tmp_path, frame_port, admin_port, **extra):
    env = {**os.environ, "IMMICH_URL": "http://127.0.0.1:9", "IMMICH_API_KEY": "k" * 20, "FRAME_DATA_DIR": str(tmp_path),
           "FRAME_ADMIN_PORT": str(admin_port), "FRAME_LOG_LEVEL": "log", **extra}
    code = f"from app.main import run; run(frame_port={frame_port}, host='127.0.0.1')"
    return subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def wait_health(port, proc, secs=20):
    end = time.time() + secs
    while time.time() < end:
        if proc.poll() is not None:
            return False
        if healthcheck.healthy(port, timeout=1):
            return True
        time.sleep(0.2)
    return False


def test_run_starts_both_and_sigterm_stops_both(tmp_path):
    fp, ap = free_port(), free_port()
    proc = start(tmp_path, fp, ap)
    try:
        assert wait_health(fp, proc) and wait_health(ap, proc)
        assert healthcheck.check([fp, ap])
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0
    assert not healthcheck.healthy(fp) and not healthcheck.healthy(ap)
    assert "Admin account created" in out and "k" * 20 not in out  # generated password shown once, never the API key
    assert "Allowed device IPs: 0" in out and "Open mode: off" in out


def test_admin_off_serves_only_the_frame(tmp_path):
    fp, ap = free_port(), free_port()
    proc = start(tmp_path, fp, ap, FRAME_ADMIN="false")
    try:
        assert wait_health(fp, proc)
        assert not healthcheck.healthy(ap)
        proc.send_signal(signal.SIGINT)
        out, _ = proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0 and "switched off" in out
    assert not (tmp_path / "admin.json").exists()


def test_taken_port_exits_1(tmp_path):
    fp, ap = free_port(), free_port()
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", ap))
        busy.listen()
        proc = start(tmp_path, fp, ap)
        out, _ = proc.communicate(timeout=30)
    assert proc.returncode == 1
    assert "could not start" in out
    assert not healthcheck.healthy(fp)  # the other server was stopped too


def test_healthcheck_ports_and_results(tmp_path):
    assert healthcheck.ports_to_check({}) == [8780, 8781]
    assert healthcheck.ports_to_check({"FRAME_ADMIN": "false"}) == [8780]
    assert healthcheck.ports_to_check({"FRAME_ADMIN_PORT": "9000"}) == [8780, 9000]
    p = free_port()
    assert not healthcheck.healthy(p)
    assert healthcheck.main({"FRAME_ADMIN": "false"}) in (0, 1)  # real 8780 may or may not be bound on this host; must not raise


def test_healthcheck_success_and_partial_failure(tmp_path):
    fp, ap = free_port(), free_port()
    proc = start(tmp_path, fp, ap)
    try:
        assert wait_health(fp, proc) and wait_health(ap, proc)
        assert healthcheck.check([fp, ap])
        assert not healthcheck.check([fp, free_port()])  # one dead port fails the whole check
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=20)


@pytest.fixture
def cli_env(tmp_path, monkeypatch):
    monkeypatch.setenv("IMMICH_URL", "http://immich.test")
    monkeypatch.setenv("IMMICH_API_KEY", "SECRET-KEY-VALUE")
    monkeypatch.setenv("FRAME_DATA_DIR", str(tmp_path))
    return tmp_path


def test_cli_reset_admin_password(cli_env, capsys):
    acct = AdminAccount(cli_env / "admin.json")
    acct.ensure("firstpassword")
    acct.change_password("firstpassword", "my-own-password")
    assert not acct.must_change() and acct.epoch() == 0
    assert cli.main(["reset-admin-password"]) == 0
    out = capsys.readouterr().out
    pw = out.split("only now): ")[1].split()[0]
    assert AdminAccount(cli_env / "admin.json").verify("admin", pw)
    assert AdminAccount(cli_env / "admin.json").must_change() and AdminAccount(cli_env / "admin.json").epoch() == 0
    assert cli.main(["reset-admin-password", "--end-sessions"]) == 0
    assert AdminAccount(cli_env / "admin.json").epoch() == 1


def test_cli_reset_without_account(cli_env, capsys):
    assert cli.main(["reset-admin-password"]) == 1


def test_cli_allow(cli_env, capsys):
    assert cli.main(["allow", " 192.168.0.7 "]) == 0
    assert cli.main(["allow", "192.168.0.7"]) == 0
    assert "already allowed" in capsys.readouterr().out
    assert cli.main(["allow", "not-an-ip"]) == 1
    assert cli.main(["allow", "1.2.3.4/24"]) == 1
    assert cli.main(["allow"]) == 64
    cfg = Config(immich_url="http://immich.test", immich_api_key="x", data_dir=cli_env)
    assert SettingsStore(cfg).effective().allow_list == ("192.168.0.7",)


def test_cli_settings_shows_sources_and_no_secrets(cli_env, capsys, monkeypatch):
    monkeypatch.setenv("FRAME_INTERVAL_S", "30")
    cli.main(["allow", "10.0.0.5"])
    capsys.readouterr()
    assert cli.main(["settings"]) == 0
    out = capsys.readouterr().out
    assert "interval_s" in out and "30" in out and "(env)" in out
    assert "10.0.0.5" in out and "(admin)" in out and "(default)" in out
    assert "SECRET-KEY-VALUE" not in out
