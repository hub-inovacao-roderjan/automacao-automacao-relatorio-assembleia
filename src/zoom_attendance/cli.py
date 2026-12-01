import argparse
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Sequence

import requests

from .attendance import build_attendance
from .auth import TokenProvider, ZoomError
from .company_resolver import resolve_company
from .config import load_company_aliases, load_settings
from .firebird_catalog import FirebirdCatalogRepository
from .logging_config import configure_logging
from .meetings import LOCAL_ZONE, fetch_attendance, list_meetings, local_timestamp, parse_timestamp
from .owner_catalog import load_owner_catalog
from .report import write_reports
from .zoom_client import ZoomClient

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def build_parser():
    parser = argparse.ArgumentParser(description="Lista e exporta a presença de assembleias do Zoom.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--listar", action="store_true", help="Lista reuniões encerradas.")
    mode.add_argument("--exportar", metavar="ID", help="Exporta o CSV e o PDF de uma reunião.")
    parser.add_argument("--de", type=date.fromisoformat, metavar="AAAA-MM-DD")
    parser.add_argument("--ate", type=date.fromisoformat, metavar="AAAA-MM-DD")
    parser.add_argument("--ocorrencia", metavar="UUID", help="Seleciona a ocorrência pelo UUID listado.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--cadastro", type=Path, metavar="CSV", help="Usa um cadastro local em vez do Firebird.")
    source.add_argument("--condominio", metavar="CÓDIGO", help="Seleciona o código do condomínio no Firebird.")
    parser.add_argument("--saida", type=Path, metavar="PASTA")
    parser.add_argument("--debug", action="store_true")
    return parser


def describe_meeting(meeting):
    topic = " ".join(meeting.topic.split())
    return f"{meeting.meeting_id} | {topic} | {local_timestamp(meeting.start_time)} | {meeting.host} | {meeting.account_alias} | {meeting.uuid}"


def select_occurrence(meetings, uuid):
    if uuid:
        meetings = [meeting for meeting in meetings if meeting.uuid == uuid]
    if not meetings:
        print("Ocorrência não encontrada no período e nas contas consultadas.", file=sys.stderr)
        return None
    if len(meetings) == 1:
        return meetings[0]
    for number, meeting in enumerate(meetings, 1):
        print(f"{number}. {describe_meeting(meeting)}", file=sys.stderr)
    if not sys.stdin.isatty():
        print("Informe --ocorrencia UUID ou reduza o período para identificar a reunião.", file=sys.stderr)
        return None
    try:
        number = int(input("Escolha o número da ocorrência: "))
    except (ValueError, EOFError):
        number = 0
    if not 1 <= number <= len(meetings):
        print("Seleção inválida.", file=sys.stderr)
        return None
    return meetings[number - 1]


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.ocorrencia and not args.exportar:
        parser.error("--ocorrencia exige --exportar.")
    if args.condominio is not None and not args.exportar:
        parser.error("--condominio exige --exportar.")
    if args.exportar is not None and (not args.exportar.isascii() or not args.exportar.isdecimal()):
        parser.error("--exportar exige um ID numérico.")
    end = args.ate or datetime.now(LOCAL_ZONE).date()
    start = args.de or end - timedelta(days=min(29, (end - date.min).days))
    if start > end:
        parser.error("--de deve ser anterior ou igual a --ate.")
    configure_logging(args.debug)
    try:
        settings = load_settings(PROJECT_ROOT)
        with requests.Session() as session:
            providers = {}
            clients = {}
            for target in settings.targets:
                if target.credentials not in providers:
                    providers[target.credentials] = TokenProvider(session, target.credentials)
                provider = providers[target.credentials]
                provider.get_token()
                clients[target.alias] = ZoomClient(session, provider, target)
            if not args.listar and args.exportar is None:
                print(f"Autenticação Zoom válida para {len(clients)} perfil(is) configurado(s).")
                return 0
            meetings = list_meetings(clients, start, end, args.exportar)
            if args.listar:
                if not meetings:
                    print("Nenhuma reunião encontrada no período.")
                else:
                    print("ID | Reunião | Início (São Paulo) | Anfitrião | Conta | UUID")
                    for meeting in meetings:
                        print(describe_meeting(meeting))
                return 0
            occurrence = select_occurrence(meetings, args.ocorrencia)
            if occurrence is None:
                return 2
            summary, participants = fetch_attendance(clients[occurrence.account_alias], occurrence)
            company = None
            if args.cadastro or (not settings.owners_dsn and args.condominio is None):
                catalog = load_owner_catalog(args.cadastro or settings.catalog_path)
            else:
                repository = FirebirdCatalogRepository(settings.owners_dsn)
                company = resolve_company(
                    occurrence.topic, repository.list_condominiums(),
                    load_company_aliases(PROJECT_ROOT) if args.condominio is None else None,
                    code=args.condominio,
                )
                meeting_date = parse_timestamp(occurrence.start_time).astimezone(LOCAL_ZONE).date()
                catalog = repository.load_owners(company.code, meeting_date)
            report = build_attendance(occurrence, participants, catalog, summary)
            if company:
                report.company_code, report.company_name = company.code, company.name
                report.company_details = company.details
            paths = write_reports(report, args.saida or settings.output_dir)
            logger.info("%s: %d confirmados, %d pendências", occurrence.account_alias, len(report.confirmed), len(report.pending))
            print(f"PDF: {paths.pdf}\nCSV: {paths.csv}")
            return 0
    except (ValueError, OSError, ZoomError) as error:
        logger.error("%s", error)
        return 1
    except KeyboardInterrupt:
        logger.warning("Operação interrompida.")
        return 130
