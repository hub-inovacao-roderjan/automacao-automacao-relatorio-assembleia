import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent


def run() -> int:
    venv_python = PROJECT_ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if sys.prefix == sys.base_prefix and venv_python.is_file():
        return subprocess.call([str(venv_python), str(PROJECT_ROOT / "main.py"), *sys.argv[1:]])

    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    try:
        from zoom_attendance.cli import main
    except ModuleNotFoundError as error:
        if error.name not in {"requests", "dotenv", "reportlab", "tzdata"}:
            raise
        print('Instale as dependências com: python -m pip install -e "."', file=sys.stderr)
        return 1
    return main()

if __name__ == "__main__":
    raise SystemExit(run())
