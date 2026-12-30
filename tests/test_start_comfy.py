import hashlib
import json
from pathlib import Path
import sys
from io import BytesIO
from unittest.mock import Mock

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
import start_comfy as launcher
import comfyui


def test_model_verification_and_reuse(tmp_path, monkeypatch):
    path = tmp_path / launcher.MODEL
    monkeypatch.setattr(launcher, "urlopen", lambda *a, **kw: BytesIO(b"sample"))
    with pytest.raises(RuntimeError, match="checksum"):
        launcher.ensure_model(path)
    assert not path.exists()
    monkeypatch.setattr(launcher, "DIGEST", hashlib.sha256(b"sample").hexdigest())
    launcher.ensure_model(path)
    assert path.read_bytes() == b"sample"
    monkeypatch.setattr(launcher, "urlopen", None)
    launcher.ensure_model(path)
    path.write_bytes(b"other")
    with pytest.raises(RuntimeError, match="checksum"):
        launcher.ensure_model(path)
    assert path.read_bytes() == b"other"


def test_settings_changed_only_after_portrait(tmp_path, monkeypatch):
    config = tmp_path / "config.json"
    config.write_text('{"image_provider":"pexels","threads":3}')
    monkeypatch.setattr(comfyui, "check_checkpoint", lambda name: None)
    generator = Mock()
    monkeypatch.setattr(comfyui, "generate", generator)
    for size in [(32, 32), (432, 768)]:
        buf = BytesIO()
        Image.new("RGB", size).save(buf, format="PNG")
        generator.return_value = buf.getvalue()
        if size[0] == 32:
            with pytest.raises(RuntimeError, match="size"):
                launcher.test_portrait(tmp_path)
            assert config.read_text() == '{"image_provider":"pexels","threads":3}'
        else:
            launcher.test_portrait(tmp_path)
    assert json.loads(config.read_text()) == {
        "image_provider": "comfyui", "threads": 3, "comfyui_checkpoint": launcher.MODEL,
    }
    assert (tmp_path / "output" / "comfy-test.png").exists()
    launcher.test_portrait(tmp_path)
    assert generator.call_count == 2


def test_server_exit_detected():
    with pytest.raises(RuntimeError, match="stopped"):
        launcher.wait_for_server(Mock())
