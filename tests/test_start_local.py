import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import start_local


def test_bootstrap_isolation_and_reuse(tmp_path):
    (tmp_path / "requirements.txt").write_text("example")
    (tmp_path / "config.example.json").write_text("{}")
    config = tmp_path / "config.json"
    config.write_bytes(b'{"existing":true}')
    python = start_local.interpreter(tmp_path / ".mpv2-runtime" / "py312")

    def run(args, check):
        if args[1] == "venv":
            assert args[2:4] == ["--python", "3.12"]
            python.parent.mkdir(parents=True)
            python.touch()
        assert check

    with patch.object(start_local, "find_uv", return_value=["uv"]), \
            patch.object(start_local.subprocess, "run", side_effect=run) as calls:
        assert start_local.setup(tmp_path) == python
        assert calls.call_count == 3
        assert config.read_bytes() == b'{"existing":true}'
        config.unlink()
        start_local.setup(tmp_path)
        assert calls.call_count == 3
        assert config.read_text() == "{}"
        (tmp_path / "requirements.txt").write_text("changed")
        calls.side_effect = OSError("install failed")
        with pytest.raises(OSError, match="install failed"):
            start_local.setup(tmp_path)
        assert not (python.parents[1] / "mpv2-ready").exists()


def test_uv_fallback_stays_local(tmp_path):
    with patch.object(start_local.shutil, "which", return_value=None), \
            patch.object(start_local.subprocess, "run") as calls:
        calls.return_value.returncode = 1
        result = start_local.find_uv(tmp_path)
        python = str(start_local.interpreter(tmp_path / "bootstrap"))
        assert result == [python, "-I", "-m", "uv"]
        assert calls.call_args.args[0][:5] == [python, "-I", "-m", "pip", "install"]
