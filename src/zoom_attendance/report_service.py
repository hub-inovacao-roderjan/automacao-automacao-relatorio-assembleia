from pathlib import Path

from .attendance import AttendanceReport, build_attendance
from .company_resolver import resolve_company
from .config import Settings, load_company_aliases
from .firebird_catalog import FirebirdCatalogRepository
from .meetings import LOCAL_ZONE, MeetingOccurrence, fetch_attendance, parse_timestamp
from .owner_catalog import load_owner_catalog
from .zoom_client import ZoomClient


class CompanyRequired(ValueError):
    pass


def build_meeting_report(
    root: Path,
    settings: Settings,
    client: ZoomClient,
    occurrence: MeetingOccurrence,
    *,
    catalog_path: Path | None = None,
    company_code: str | None = None,
) -> AttendanceReport:
    company = None
    if catalog_path or (not settings.owners_dsn and company_code is None):
        catalog = load_owner_catalog(catalog_path or settings.catalog_path)
    else:
        repository = FirebirdCatalogRepository(settings.owners_dsn)
        companies = repository.list_condominiums()
        aliases = load_company_aliases(root) if company_code is None else None
        try:
            company = resolve_company(occurrence.topic, companies, aliases, code=company_code)
        except ValueError as error:
            raise CompanyRequired(str(error)) from error
        meeting_date = parse_timestamp(occurrence.start_time).astimezone(LOCAL_ZONE).date()
        catalog = repository.load_owners(company.code, meeting_date)

    summary, participants = fetch_attendance(client, occurrence)
    report = build_attendance(occurrence, participants, catalog, summary)
    if company:
        report.company_code = company.code
        report.company_name = company.name
        report.company_details = company.details
    return report
