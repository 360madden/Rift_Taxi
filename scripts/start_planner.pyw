"""Start the local planner, check it headlessly, or rebuild its private page."""
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "artifacts" / "route-planner" / "RiftTaxiPrototype.html"
HOST = ROOT / "scripts" / "prototype_host.cjs"


def _build():
    from scripts.build_prototype import build
    build()


def _launch(args):
    if args not in ([], ["--check"], ["--build"]):
        raise ValueError("Use no arguments, --check or --build.")
    if args == ["--build"] or not PAGE.is_file():
        _build()
        if not PAGE.is_file():
            raise RuntimeError("The planner page was not created.")
    if args == ["--build"]:
        return "Offline planner page rebuilt."

    # The host pipes JSON through the console interpreter even when this
    # launcher was opened by pythonw.exe with no console attached.
    python = Path(sys.executable).with_name("python.exe")
    if not python.is_absolute() or python.drive.startswith("\\\\") or not python.is_file():
        raise RuntimeError("Cannot find python.exe beside the planner interpreter.")
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js is required to open the offline planner.")
    if not HOST.is_file():
        raise RuntimeError("The local planner host is missing.")
    child = subprocess.run(
        [node, str(HOST), str(python), *args], cwd=ROOT, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if child.returncode:
        raise RuntimeError(child.stderr.strip() or "The offline planner host failed.")
    return child.stdout.strip()


def _dialog(message):
    from tkinter import messagebox
    messagebox.showerror("RiftTaxi Planner", message)


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    try:
        result = _launch(args)
    except Exception as error:
        # Keep headless diagnostics to one bounded line, without a traceback.
        reason = "".join(c for c in str(error).split("\n", 1)[0] if c.isprintable())[:400]
        message = "RiftTaxi startup failed. " + (reason or "Check the local planner files.")
        if not args:
            _dialog(message)
        elif sys.stderr is not None:
            print(message, file=sys.stderr)
        return 1
    if args and result and sys.stdout is not None:
        print(result)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
