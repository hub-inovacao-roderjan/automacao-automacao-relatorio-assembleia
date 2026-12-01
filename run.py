import os
import sys
from pathlib import Path

from waitress import serve

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from zoom_attendance.portal_api import create_app


if __name__ == "__main__":
    serve(
        create_app(PROJECT_ROOT, os.environ["ASSEMBLY_REPORTS_INTERNAL_TOKEN"]),
        host="127.0.0.1",
        port=int(os.environ.get("FRONTEND_PORT", "8233")),
    )
