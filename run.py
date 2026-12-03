import argparse
import os
import sys
from pathlib import Path
from secrets import token_urlsafe

from waitress import serve

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from zoom_attendance.portal_api import create_app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Inicia os Relatórios de Assembleias.")
    parser.add_argument("--standalone", action="store_true", help="Abre uma sessão local sem o Portal Hub.")
    args = parser.parse_args()
    port = int(os.environ.get("FRONTEND_PORT", "8233"))
    if args.standalone:
        token = token_urlsafe(32)
        print(f"Abra a sessão local: http://127.0.0.1:{port}/local-session?token={token}", flush=True)
    else:
        token = os.environ["ASSEMBLY_REPORTS_INTERNAL_TOKEN"]
    serve(create_app(PROJECT_ROOT, token, standalone=args.standalone), host="127.0.0.1", port=port)
