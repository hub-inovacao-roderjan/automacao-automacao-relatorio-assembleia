import argparse
import csv
import json
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from pathlib import Path

PREVIEW_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PREVIEW_ROOT.parent / "src"))

from zoom_attendance.attendance import AttendanceReport
from zoom_attendance.attendance_pdf import write_pdf
from zoom_attendance.meetings import MeetingOccurrence


MEETINGS = {
    "10001": MeetingOccurrence(
        "demonstracao", "10001", "demo-10001", "Assembleia ordinária · Jardim das Flores",
        "2026-11-18T22:00:00Z", "assembleias01@example.com",
    ),
    "10002": MeetingOccurrence(
        "demonstracao", "10002", "demo-10002", "Assembleia extraordinária · Parque das Águas",
        "2026-11-25T21:30:00Z", "assembleias02@example.com",
    ),
}
COMPANIES = {"10001": "Jardim das Flores", "10002": "Parque das Águas"}
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


def load_entries(meeting_id: str):
    with (PREVIEW_ROOT / "participants.csv").open(encoding="utf-8", newline="") as stream:
        return [
            {"name": row["name"], "unit": row["unit"]}
            for row in csv.DictReader(stream, delimiter=";")
            if row["meeting_id"] == meeting_id
        ]


def validate_entries(entries, expected_count):
    if not isinstance(entries, list) or len(entries) != expected_count or not entries:
        raise ValueError("A lista de participantes está incompleta.")
    reviewed_entries = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Participante inválido.")
        name, unit = entry.get("name"), entry.get("unit")
        if not isinstance(name, str) or not isinstance(unit, str):
            raise ValueError("Confira o nome e a unidade dos participantes.")
        name, unit = " ".join(name.split()), " ".join(unit.split())
        if not name or len(name) > 150 or len(unit) > 24:
            raise ValueError("Preencha todos os nomes e confira o tamanho dos campos.")
        reviewed_entries.append((name, unit))
    return reviewed_entries


class PreviewHandler(BaseHTTPRequestHandler):
    def send_body(self, status, body: bytes, content_type, *, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, payload):
        self.send_body(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        if self.path in ASSETS:
            filename, content_type = ASSETS[self.path]
            self.send_body(HTTPStatus.OK, (PREVIEW_ROOT / filename).read_bytes(), content_type)
            return
        if self.path == "/api/meetings":
            meetings = [
                {"id": meeting_id, "topic": meeting.topic, "host": meeting.host,
                 "startTime": meeting.start_time, "company": COMPANIES[meeting_id]}
                for meeting_id, meeting in MEETINGS.items()
            ]
            self.send_json(HTTPStatus.OK, meetings)
            return
        meeting_id = self.path.removeprefix("/api/participants/")
        if self.path.startswith("/api/participants/") and meeting_id in MEETINGS:
            self.send_json(HTTPStatus.OK, load_entries(meeting_id))
            return
        self.send_json(HTTPStatus.NOT_FOUND, {"error": "Página ou reunião não encontrada."})

    def do_POST(self):
        if self.path != "/api/pdf":
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Ação não encontrada."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 32_768:
                raise ValueError("A solicitação tem tamanho inválido.")
            payload = json.loads(self.rfile.read(size))
            meeting_id = payload.get("meetingId") if isinstance(payload, dict) else None
            if not isinstance(meeting_id, str) or meeting_id not in MEETINGS:
                raise ValueError("Selecione uma reunião válida.")
            entries = validate_entries(payload.get("entries"), len(load_entries(meeting_id)))
        except ValueError as error:
            message = str(error) if not isinstance(error, (json.JSONDecodeError, UnicodeError)) else "Solicitação inválida."
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": message})
            return

        report = AttendanceReport(MEETINGS[meeting_id], [], [], [], {}, {}, company_name=COMPANIES[meeting_id])
        document = BytesIO()
        write_pdf(report, document, reviewed_entries=entries)
        self.send_body(HTTPStatus.OK, document.getvalue(), "application/pdf", filename=f"lista-de-presenca-{meeting_id}.pdf")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Abre o preview da lista de presença.")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with HTTPServer(("127.0.0.1", args.port), PreviewHandler) as server:
        print(f"Preview disponível em http://127.0.0.1:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
