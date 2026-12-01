import hmac
import json
from dataclasses import asdict
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from dotenv import dotenv_values
from flask import Flask, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

from .attendance import presence_entries
from .attendance_pdf import write_pdf
from .auth import TokenProvider, ZoomError
from .config import load_settings
from .meetings import list_meetings
from .report import write_csv
from .report_service import build_meeting_report
from .zoom_client import ZoomClient

MAX_PERIOD_DAYS = 92


class InvalidInput(ValueError):
    pass


def parse_period(payload: dict) -> tuple[date, date]:
    try:
        start, end = (date.fromisoformat(payload[key]) for key in ("start", "end"))
        if any(payload[key] != day.isoformat() for key, day in (("start", start), ("end", end))):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise InvalidInput("Informe as datas inicial e final no formato AAAA-MM-DD.") from None
    if not 0 <= (end - start).days < MAX_PERIOD_DAYS:
        raise InvalidInput("Informe um período de até 92 dias, com as datas em ordem.")
    return start, end


def parse_review(entries: object, expected_count: int) -> list[tuple[str, str]]:
    if not isinstance(entries, list) or not entries or len(entries) != expected_count:
        raise InvalidInput("A lista revisada está incompleta.")
    reviewed = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise InvalidInput("Participante inválido.")
        name, unit = entry.get("name"), entry.get("unit")
        if not isinstance(name, str) or not isinstance(unit, str):
            raise InvalidInput("Confira o nome e a unidade dos participantes.")
        name, unit = " ".join(name.split()), " ".join(unit.split())
        if not name or len(name) > 150 or len(unit) > 24:
            raise InvalidInput("Preencha os nomes e confira o tamanho dos campos.")
        reviewed.append((name, unit))
    return reviewed


def create_app(root: Path, internal_token: str) -> Flask:
    if not internal_token:
        raise InvalidInput("Configure o token interno do PortalHub.")
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
    token_bytes = internal_token.encode("utf-8")

    @app.before_request
    def require_portal():
        if request.endpoint != "health" and not hmac.compare_digest(
            request.headers.get("X-Assembly-Internal-Token", "").encode("utf-8"), token_bytes
        ):
            return jsonify(message="Acesso interno restrito ao PortalHub."), 403
        return None

    @app.after_request
    def prevent_caching(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(message="Requisição inválida ou indisponível."), error.code

    @app.errorhandler(Exception)
    def unexpected_error(error):
        app.logger.error("Falha interna na operação de assembleias (%s).", type(error).__name__)
        return jsonify(message="Não foi possível processar o relatório de assembleia."), 500

    @app.get("/health")
    def health():
        return jsonify(service="assembly_reports_backend")

    def load_report(payload: dict, operation: str):
        start, end = parse_period(payload)
        if dotenv_values(root / ".env", interpolate=False).get("ASSEMBLY_REPORTS_ENABLED") != "true":
            return jsonify(message="A consulta ao Zoom está desabilitada no app de Assembleias."), 503
        try:
            settings = load_settings(root, environment={})
        except (ValueError, OSError):
            return jsonify(message="Confira as credenciais Zoom e a configuração no app de Assembleias."), 503

        with requests.Session() as session:
            providers = {}
            clients = {}
            for target in settings.targets:
                if target.credentials not in providers:
                    providers[target.credentials] = TokenProvider(session, target.credentials)
                clients[target.alias] = ZoomClient(session, providers[target.credentials], target)

            if operation == "meetings":
                return jsonify(meetings=[asdict(meeting) for meeting in list_meetings(clients, start, end)])

            alias, uuid, meeting_id = (payload.get(key) for key in ("account_alias", "uuid", "meeting_id"))
            if not isinstance(alias, str) or alias not in clients or not isinstance(uuid, str) or not 0 < len(uuid) <= 256:
                raise InvalidInput("Selecione uma ocorrência válida.")
            if not isinstance(meeting_id, str) or not meeting_id.isascii() or not meeting_id.isdecimal() or len(meeting_id) > 20:
                raise InvalidInput("Selecione uma reunião válida.")
            company_code = payload.get("company_code") or None
            if company_code is not None and (
                not isinstance(company_code, str) or not company_code.isascii()
                or not company_code.isdecimal() or len(company_code) > 3 or not settings.owners_dsn
            ):
                raise InvalidInput("Informe um código de condomínio válido com o Firebird configurado.")
            client = clients[alias]
            meeting = next(
                (row for row in list_meetings({alias: client}, start, end, meeting_id) if row.uuid == uuid),
                None,
            )
            if meeting is None:
                return jsonify(message="Ocorrência não encontrada no período selecionado."), 404
            try:
                report = build_meeting_report(root, settings, client, meeting, company_code=company_code)
            except (ValueError, OSError):
                return jsonify(message=(
                    "Confira o cadastro de proprietários e o DSN do Firebird. "
                    "Se o condomínio não for identificado pelo assunto, informe o código."
                )), 422

        entries = presence_entries(report)
        snapshot_data = json.dumps([asdict(meeting), report.company_code, report.company_name, entries], ensure_ascii=False)
        snapshot = hmac.digest(token_bytes, snapshot_data.encode("utf-8"), "sha256").hex()
        if operation == "preview":
            return jsonify(
                company=report.company_name,
                entries=[{"name": name, "unit": unit} for name, unit in entries],
                snapshot=snapshot,
            )

        submitted_snapshot = payload.get("snapshot")
        if not isinstance(submitted_snapshot, str) or not hmac.compare_digest(
            snapshot.encode("ascii"), submitted_snapshot.encode("utf-8")
        ):
            return jsonify(message="A lista de presença mudou. Carregue a prévia novamente."), 409
        if operation == "pdf":
            reviewed = parse_review(payload.get("entries"), len(entries))
            document = BytesIO()
            write_pdf(report, document, reviewed_entries=reviewed)
            document.seek(0)
            return send_file(document, mimetype="application/pdf", as_attachment=True, download_name=f"lista-de-presenca-{meeting_id}.pdf")

        with TemporaryDirectory(prefix="assembly-report-") as directory:
            csv_path = Path(directory) / "participantes.csv"
            write_csv(report, csv_path)
            document = BytesIO(csv_path.read_bytes())
        return send_file(document, mimetype="text/csv", as_attachment=True, download_name=f"participantes-{meeting_id}.csv")

    def dispatch(payload: object, operation: str):
        if not isinstance(payload, dict):
            return jsonify(message="Envie um objeto JSON válido."), 400
        try:
            return load_report(payload, operation)
        except ZoomError:
            app.logger.warning("Consulta ao Zoom indisponível na operação %s.", operation)
            return jsonify(message="Não foi possível consultar o Zoom. Confira os escopos e a disponibilidade da conta."), 502
        except InvalidInput as error:
            return jsonify(message=str(error)), 400

    @app.get("/api/meetings")
    def meetings():
        return dispatch(request.args.to_dict(), "meetings")

    @app.post("/api/preview")
    def preview():
        return dispatch(request.get_json(), "preview")

    @app.post("/api/export/<any(pdf,csv):file_format>")
    def export(file_format):
        return dispatch(request.get_json(), file_format)

    return app
