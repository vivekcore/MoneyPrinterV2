"""Bootstrap MPV2 with any recent Python, keeping the app on Python 3.12."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def interpreter(folder):
    return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def find_uv(runtime):
    installed = shutil.which("uv")
    if installed:
        return [installed]
    bootstrap = runtime / "bootstrap"
    python = interpreter(bootstrap)
    if not python.exists():
        subprocess.run([sys.executable, "-I", "-m", "venv", str(bootstrap)], check=True)
    command = [str(python), "-I", "-m", "uv"]
    if subprocess.run([*command, "--version"], capture_output=True).returncode:
        subprocess.run([str(python), "-I", "-m", "pip", "install", "uv>=0.8"], check=True)
    return command


def setup(root):
    runtime = root / ".mpv2-runtime"
    runtime.mkdir(exist_ok=True)
    env = runtime / "py312"
    python = interpreter(env)
    requirements = root / "requirements.txt"
    stamp = env / "mpv2-ready"
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    ready = stamp.exists() and stamp.read_text() == digest
    if not python.exists() or not ready:
        uv = find_uv(runtime)
        if not python.exists():
            print("Preparing a separate Python 3.12 environment...", flush=True)
            subprocess.run([*uv, "venv", "--python", "3.12", str(env)], check=True)
        else:
            stamp.unlink(missing_ok=True)
        subprocess.run([str(python), "-I", "-c",
                        "import sys; sys.exit(sys.version_info[:2] != (3, 12))"], check=True)
        print("Installing MPV2 requirements. First setup may take several minutes.", flush=True)
        subprocess.run([*uv, "pip", "install", "--python", str(python),
                        "-r", str(requirements)], check=True)
        stamp.write_text(digest)

    config = root / "config.json"
    if not config.exists():
        template = (root / "config.example.json").read_bytes()
        with config.open("xb") as out:
            out.write(template)
    return python


if __name__ == "__main__":
    os.chdir(ROOT)
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        os.environ.pop(key, None)
    try:
        app_python = setup(ROOT)
        if "--setup-only" not in sys.argv:
            os.environ["PATH"] = str(app_python.parent) + os.pathsep + os.environ["PATH"]
            subprocess.run([str(app_python), "src/cli.py", "dashboard"], check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"MPV2 could not start. {exc}")
