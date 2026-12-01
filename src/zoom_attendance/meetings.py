import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo

from .auth import ZoomError
from .zoom_client import ZoomClient, encode_report_uuid

logger = logging.getLogger(__name__)
LOCAL_ZONE = ZoneInfo("America/Sao_Paulo")


@dataclass(frozen=True)
class MeetingOccurrence:
    account_alias: str
    meeting_id: str
    uuid: str
    topic: str
    start_time: str
    host: str


def parse_timestamp(value: str, *, default_timezone: tzinfo | None = None) -> datetime:
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None:
        if default_timezone is not None and len(value) > 10 and value[10] in " T":
            return timestamp.replace(tzinfo=default_timezone)
        raise ValueError("Horário do Zoom sem fuso horário.")
    return timestamp


def local_timestamp(value: str | None) -> str:
    return parse_timestamp(value).astimezone(LOCAL_ZONE).strftime("%d/%m/%Y %H:%M:%S") if value else ""


def date_windows(start: date, end: date):
    if start > end:
        raise ValueError("A data inicial deve ser anterior ou igual à final.")
    while start <= end:
        window_end = start + timedelta(days=min(29, (end - start).days))
        yield start, window_end
        if window_end == end:
            break
        start = window_end + timedelta(days=1)


def list_meetings(clients: dict[str, ZoomClient], start: date, end: date, meeting_id: str | None = None):
    results = {}
    for alias, client in clients.items():
        count = 0
        missing_host = 0
        for window_start, window_end in date_windows(start, end):
            params = {"from": window_start.isoformat(), "to": window_end.isoformat(), "meeting_type": "meeting", "page_size": 100}
            if meeting_id:
                params["search_key"] = meeting_id
            for raw in client.iter_items("/report/history_meetings", params, "history_meetings", operation="histórico"):
                host = str(raw.get("host_email") or raw.get("email") or "").strip().lower()
                if not host:
                    host = client.target.host_ids.get(str(raw.get("host_id") or ""), "")
                if not host:
                    missing_host += 1
                    continue
                current_id = str(raw.get("meeting_id") or raw.get("id") or "")
                if host not in client.target.hosts or (meeting_id and current_id != meeting_id):
                    continue
                uuid = raw.get("meeting_uuid") or raw.get("uuid")
                start_time = raw.get("start_time")
                if not current_id.isascii() or not current_id.isdecimal() or not isinstance(uuid, str) or not isinstance(start_time, str):
                    raise ZoomError(f"{alias}: identificador ou horário ausente no histórico.")
                # O histórico pode omitir o fuso mesmo para horários em UTC.
                start_time = parse_timestamp(start_time, default_timezone=timezone.utc).isoformat()
                results[(alias, uuid)] = MeetingOccurrence(alias, current_id, uuid, str(raw.get("topic") or "(Sem assunto)"), start_time, host)
                count += 1
        if missing_host:
            raise ZoomError(f"{alias}: {missing_host} ocorrências sem anfitrião identificável. Confira host_ids em config/zoom.local.toml.")
        logger.info("%s: %d ocorrências dos anfitriões no período", alias, count)
    return sorted(results.values(), key=lambda meeting: parse_timestamp(meeting.start_time), reverse=True)


def fetch_attendance(client: ZoomClient, occurrence: MeetingOccurrence):
    path = f"/report/meetings/{encode_report_uuid(occurrence.uuid)}"
    summary = client.get_json(path, operation="resumo")
    participants = list(client.iter_items(f"{path}/participants", {"page_size": 100, "include_fields": "registrant_id"}, "participants", operation="participantes"))
    logger.info("%s: %d registros de participantes coletados", occurrence.account_alias, len(participants))
    return summary, participants
