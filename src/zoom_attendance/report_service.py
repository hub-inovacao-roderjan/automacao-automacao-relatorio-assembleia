from pathlib import Path

from .attendance import AttendanceReport, build_attendance
from .company_resolver import resolve_company
from .config import Settings, load_company_aliases
from .firebird_catalog import FirebirdCatalogRepository
from .meetings import LOCAL_ZONE, MeetingOccurrence, fetch_attendance, parse_timestamp
from .owner_catalog import load_owner_catalog
from .zoom_client import ZoomClient


def build_meeting_report(
    root: Path,
    settings: Settings,
    client: ZoomClient,
    occurrence: MeetingOccurrence,
    *,
    catalog_path: Path | None = None,
    company_code: str | None = None,
) -> AttendanceReport:
    summary, participants = fetch_attendance(client, occurrence)
    company = None
    if catalog_path or (not settings.owners_dsn and company_code is None):
        catalog = load_owner_catalog(catalog_path or settings.catalog_path)
    else:
        repository = FirebirdCatalogRepository(settings.owners_dsn)
        company = resolve_company(
            occurrence.topic,
            repository.list_condominiums(),
            load_company_aliases(root) if company_code is None else None,
            code=company_code,
        )
        meeting_date = parse_timestamp(occurrence.start_time).astimezone(LOCAL_ZONE).date()
        catalog = repository.load_owners(company.code, meeting_date)

    report = build_attendance(occurrence, participants, catalog, summary)
    if company:
        report.company_code = company.code
        report.company_name = company.name
        report.company_details = company.details
    return report
