"""Install and start an isolated NVIDIA ComfyUI for the local MPV2 checkout."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from start_local import find_uv, interpreter, setup

TAG = "v0.50.0"
REVISION = "908b255d84823bcd8449ce149bdd1ef3706a6490"
MODEL = "v1-5-pruned-emaonly.safetensors"
MODEL_URL = "https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/main/" + MODEL
DIGEST = "6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa"
RUNTIME = ROOT / ".mpv2-runtime"
SERVER = RUNTIME / "ComfyUI"
GPU_ENV = RUNTIME / "comfy312"


def run(*args, **kwargs):
    subprocess.run(list(map(str, args)), check=True, **kwargs)


def ensure_model(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    candidate = path if path.exists() else path.with_suffix(".part")
    if candidate != path:
        print("Downloading SD 1.5 (4.27 GB). Keep this window open.", flush=True)
        with urlopen(MODEL_URL, timeout=120) as response, candidate.open("wb") as stream:
            total = 0
            while chunk := response.read(4 * 1024 * 1024):
                stream.write(chunk)
                total += len(chunk)
                print(f"\r{total // 1_000_000} MB downloaded", end="", flush=True)
        print()
    print("Checking model SHA-256...", flush=True)
    with candidate.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
            raise RuntimeError(f"Unexpected checkpoint checksum. Check {candidate} before retrying.")
    if candidate != path:
        candidate.replace(path)


def install():
    if not SERVER.exists():
        run("git", "clone", "--depth", "1", "--branch", TAG,
            "https://github.com/Comfy-Org/ComfyUI.git", SERVER)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=SERVER, text=True).strip()
    if sha != REVISION:
        raise RuntimeError(f"Unexpected ComfyUI revision in {SERVER}. No files replaced.")
    python = interpreter(GPU_ENV)
    stamp = GPU_ENV / "mpv2-comfy-ready"
    if not python.exists() or not stamp.exists() or stamp.read_text() != REVISION:
        uv = find_uv(RUNTIME)
        if not python.exists():
            run(*uv, "venv", "--python", "3.12", GPU_ENV)
        install_cmd = [*uv, "pip", "install", "--python", python]
        run(*install_cmd, "torch", "torchvision", "torchaudio",
            "--index-url", "https://download.pytorch.org/whl/cu130")
        run(*install_cmd, "-r", SERVER / "requirements.txt", cwd=SERVER)
        stamp.write_text(REVISION)
    run(python, "-I", "-c", "import torch, sys; "
        "sys.exit('CUDA unavailable. Check your NVIDIA driver.') if not torch.cuda.is_available() "
        "else print('GPU:', torch.cuda.get_device_name(0))")
    ensure_model(SERVER / "models" / "checkpoints" / MODEL)
    return python


def test_portrait(root):
    # Runs inside MPV2's environment. Use temporary settings until the PNG is valid.
    sys.path.insert(0, str(root / "src"))
    import comfyui
    import config
    import image_provider
    from PIL import Image

    settings = {"image_provider": "comfyui", "comfyui_checkpoint": MODEL}
    output = root / "output" / "comfy-test.png"
    comfyui.check_checkpoint(MODEL)
    with config.use_data_dir(str(root)):
        config.load_config()
        if (output.is_file() and config.get_image_provider() == "comfyui"
                and config.get_comfyui_checkpoint() == MODEL):
            print("ComfyUI ready. Previous test:", output)
            return
        output.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as tmp, config.use_data_dir(tmp):
            (Path(tmp) / "config.json").write_text(json.dumps(settings))
            preview = Path(tmp) / "test.png"
            image_provider.generate_image(
                "A red paper kite above rolling green hills, golden sunlight, cinematic photo",
                str(preview),
            )
            with Image.open(preview) as image:
                image.load()
                if image.format != "PNG" or image.size != (432, 768):
                    raise RuntimeError("Unexpected image format or size. Settings unchanged.")
            preview.replace(output)
        config.save_config(settings)
        print("MPV2 image test passed:", output, flush=True)


def wait_for_server(process):
    for _ in range(180):
        if process.poll() is not None:
            raise RuntimeError("ComfyUI stopped. Check its console output above.")
        try:
            with socket.create_connection(("127.0.0.1", 8188), timeout=1):
                return
        except OSError:
            time.sleep(1)
    raise RuntimeError("ComfyUI did not start within three minutes.")


def main():
    os.chdir(ROOT)
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        os.environ.pop(key, None)
    if os.environ.get("MPV2_HOSTED") == "1" or os.environ.get("MPV2_DATA_DIR"):
        raise RuntimeError("Use a local checkout without MPV2_HOSTED or MPV2_DATA_DIR.")
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8188)) == 0:
            raise RuntimeError("Port 8188 is busy. Stop the existing server before starting this one.")
    app = setup(ROOT)
    python = install()
    process = subprocess.Popen([str(python), "main.py", "--listen", "127.0.0.1",
                                "--port", "8188", "--lowvram"], cwd=SERVER)
    try:
        wait_for_server(process)
        run(app, "-I", __file__, "--portrait")
        print("Leave this window open. ComfyUI is running at http://127.0.0.1:8188", flush=True)
        process.wait()
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--portrait"]:
            test_portrait(ROOT)
        else:
            main()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"ComfyUI: {exc}")
