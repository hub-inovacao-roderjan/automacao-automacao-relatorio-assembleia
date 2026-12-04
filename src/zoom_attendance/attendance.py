from collections import defaultdict
from dataclasses import dataclass

from .meetings import MeetingOccurrence, parse_timestamp
from .owner_catalog import (
    AMBIGUOUS_OWNER, DEVICE_PREFIX, UNIT_LABEL, UNIT_TOKEN, Owner, OwnerCatalog, normalize_name,
)


@dataclass
class AttendanceRow:
    raw: dict
    name: str
    owner: Owner | None = None
    reason: str = ""
    reported_unit: str = ""
    display_name: str = ""


@dataclass
class AttendanceReport:
    meeting: MeetingOccurrence
    rows: list[AttendanceRow]
    confirmed: list[Owner]
    pending: list[tuple[str, str]]
    summary: dict
    presence_seconds: dict[Owner, int]
    company_code: str = ""
    company_name: str = ""
    company_details: tuple[str, ...] = ()


def presence_identity(raw: dict, index: int) -> tuple[str, str | int]:
    for key in ("participant_user_id", "registrant_id"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            return key, value.strip()
    return "row", index


def presence_name_priority(row: AttendanceRow) -> tuple[bool, bool, bool]:
    name = row.display_name or row.name.strip()
    label = normalize_name(UNIT_TOKEN.sub("", UNIT_LABEL.sub("", name))).strip(" :–—-.,")
    personal_name = bool(label) and DEVICE_PREFIX.fullmatch(label) is None
    return bool(row.reported_unit and row.display_name), personal_name, bool(row.reported_unit or name)


def split_presence_entries(report: AttendanceReport) -> tuple[set[Owner], list[tuple[str, str]]]:
    groups = defaultdict(list)
    for index, row in enumerate(report.rows):
        if row.raw.get("status") == "in_meeting":
            groups[presence_identity(row.raw, index)].append(row)

    owners = set()
    entries = []
    unmatched = defaultdict(list)
    for identity, group in groups.items():
        owner = group[0].owner
        if owner:
            owners.add(owner)
            continue
        row = max(group, key=presence_name_priority)
        name = row.display_name or row.name.strip() or "(Sem nome no Zoom)"
        entry = (name, row.reported_unit)
        name_key = normalize_name(row.display_name)
        if row.reported_unit and name_key and DEVICE_PREFIX.fullmatch(name_key) is None:
            unmatched[(name_key, row.reported_unit)].append((identity[0] != "row", entry))
        else:
            entries.append(entry)

    for candidates in unmatched.values():
        identified = [entry for has_id, entry in candidates if has_id]
        entries.extend(identified)
        # Sem um ID único para associar, preserve uma linha das conexões sem ID.
        if len(identified) != 1:
            anonymous = next((entry for has_id, entry in candidates if not has_id), None)
            if anonymous is not None:
                entries.append(anonymous)
    return owners, entries


def entry_sort_key(entry: tuple[str, ...]):
    name, unit = entry[:2]
    return not unit, unit, name.casefold(), name


def presence_entries(report: AttendanceReport) -> list[tuple[str, str]]:
    owners, entries = split_presence_entries(report)
    entries.extend((owner.official_name, owner.unit) for owner in owners)
    return sorted(entries, key=entry_sort_key)


def review_entries(report: AttendanceReport, catalog: OwnerCatalog) -> list[dict[str, str]]:
    owners_with_presence, unmatched = split_presence_entries(report)
    rows = [
        (owner.official_name, owner.unit, "both" if owner in owners_with_presence else "catalog")
        for owner in catalog.owners | owners_with_presence
    ]
    rows.extend((name, unit, "zoom") for name, unit in unmatched)
    return [
        {"name": name, "unit": unit, "source": source}
        for name, unit, source in sorted(rows, key=entry_sort_key)
    ]


def union_seconds(intervals) -> int:
    seconds = 0.0
    end = None
    for start, stop in sorted(set(intervals)):
        if end is None or start >= end:
            seconds += (stop - start).total_seconds()
        elif stop > end:
            seconds += (stop - end).total_seconds()
        if end is None or stop > end:
            end = stop
    return int(seconds)


def build_attendance(meeting: MeetingOccurrence, participants: list[dict], catalog: OwnerCatalog, summary: dict | None = None):
    rows = []
    pending = []
    groups = defaultdict(list)
    for index, raw in enumerate(participants):
        name = str(raw.get("name") or raw.get("user_name") or "")
        row = AttendanceRow(raw, name)
        rows.append(row)
        if raw.get("status") == "in_meeting":
            row.reported_unit, row.display_name, ambiguous_unit = catalog.unit_hint(name)
            if ambiguous_unit:
                row.reason = AMBIGUOUS_OWNER
            else:
                row.owner, row.reason = catalog.match(
                    row.display_name, str(raw.get("user_email") or ""), unit=row.reported_unit,
                )
            groups[presence_identity(raw, index)].append(row)
        elif raw.get("status") == "in_waiting_room":
            row.reason = "Sala de espera"
        else:
            row.reason = "Situação de presença não informada"
            pending.append((name or "(Sem nome no Zoom)", row.reason))

    intervals = defaultdict(list)
    for group in groups.values():
        owners = {row.owner for row in group if row.owner is not None}
        units = {owner.unit for owner in owners} | {row.reported_unit for row in group if row.reported_unit}
        ambiguous = len(owners) > 1 or len(units) > 1 or any(row.reason == AMBIGUOUS_OWNER for row in group)
        if len(owners) != 1 or ambiguous:
            for row in group:
                if ambiguous:
                    row.owner, row.reason = None, "Identificação ambígua"
                    row.reported_unit, row.display_name = "", ""
                entry = (row.name or "(Sem nome no Zoom)", row.reason)
                if entry not in pending or len(group) == 1:
                    pending.append(entry)
            continue
        owner = owners.pop()
        owner_intervals = intervals[owner]
        for row in group:
            row.owner, row.reason = owner, ""
            start, end = row.raw.get("join_time"), row.raw.get("leave_time")
            if start and end:
                join, leave = parse_timestamp(start), parse_timestamp(end)
                if leave >= join:
                    owner_intervals.append((join, leave))

    confirmed = sorted(intervals, key=lambda owner: (owner.official_name.casefold(), owner.unit))
    return AttendanceReport(meeting, rows, confirmed, pending, summary or {}, {owner: union_seconds(intervals[owner]) for owner in confirmed})
