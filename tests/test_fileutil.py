import os
import stat
import pytest
from app import fileutil


def test_atomic_write_creates_file_with_mode(tmp_path):
    p = tmp_path / "sub" / "x.json"
    fileutil.atomic_write(p, "hello")
    assert p.read_text() == "hello"
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    assert not (tmp_path / "sub" / "x.json.part").exists()


def test_atomic_write_replaces_and_ignores_stale_part(tmp_path):
    p = tmp_path / "x"
    p.write_text("old")
    (tmp_path / "x.part").write_text("junk")
    fileutil.atomic_write(p, "new")
    assert p.read_text() == "new"


def test_failed_replace_keeps_old_file_and_cleans_up(tmp_path, monkeypatch):
    p = tmp_path / "x"
    p.write_text("old")
    monkeypatch.setattr(os, "replace", lambda *a: (_ for _ in ()).throw(OSError("boom")))
    with pytest.raises(OSError):
        fileutil.atomic_write(p, "new")
    assert p.read_text() == "old"
    assert not (tmp_path / "x.part").exists()


def test_locked_creates_lock_file_and_can_be_retaken(tmp_path):
    with fileutil.locked(tmp_path / "a.lock"):
        assert (tmp_path / "a.lock").exists()
    with fileutil.locked(tmp_path / "a.lock"):
        pass
