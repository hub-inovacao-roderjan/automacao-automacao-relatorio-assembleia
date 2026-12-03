import logging
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import requests

from .auth import TokenProvider, ZoomError, api_code, response_object
from .config import AccountTarget

logger = logging.getLogger(__name__)

REPORT_SCOPES = {
    "histórico": "list_history_meetings",
    "resumo": "meeting",
    "participantes": "list_meeting_participants",
}


def encode_report_uuid(uuid: str) -> str:
    encoded = quote(uuid, safe="")
    return quote(encoded, safe="") if uuid.startswith("/") or "//" in uuid else encoded


def retry_delay(header: str | None, attempt: int) -> float:
    if header:
        if header.isascii() and header.isdecimal():
            return float(header)
        try:
            date = parsedate_to_datetime(header)
            return max(0.0, (date - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            pass
    return 2 ** (attempt - 1)


class ZoomRateLimitError(ZoomError):
    pass


class ZoomClient:
    def __init__(self, session: requests.Session, tokens: TokenProvider, target: AccountTarget):
        self.session = session
        self.tokens = tokens
        self.target = target

    def get_json(self, path, params=None, *, operation):
        prefix = f"/accounts/{quote(self.target.target_account_id, safe='')}" if self.target.target_account_id else ""
        url = f"https://api.zoom.us/v2{prefix}{path}"
        refreshed = False
        attempt = 1
        while True:
            started = time.monotonic()
            try:
                response = self.session.get(
                    url, params=params, timeout=20, allow_redirects=False,
                    headers={"Authorization": f"Bearer {self.tokens.get_token()}"},
                )
            except (requests.ConnectionError, requests.Timeout):
                response = None
            except requests.RequestException:
                raise ZoomError(f"{self.target.alias}: falha na operação {operation}.") from None
            status = response.status_code if response is not None else 0
            code = api_code(response) if response is not None else "-"
            logger.debug("%s %s HTTP=%s Zoom=%s duração=%.2fs", self.target.alias, operation, status, code, time.monotonic() - started)
            if status == 200:
                payload = response_object(response)
                if not payload:
                    raise ZoomError(f"{self.target.alias}: resposta inválida em {operation}.")
                return payload
            if status == 401 and not refreshed:
                self.tokens.get_token(force_refresh=True)
                refreshed = True
                continue
            if (status in (0, 429) or 500 <= status < 600) and attempt < 3:
                delay = retry_delay(response.headers.get("Retry-After") if response is not None else None, attempt)
                if delay <= 60:
                    logger.warning("%s %s: nova tentativa em %.1fs", self.target.alias, operation, delay)
                    time.sleep(delay)
                    attempt += 1
                    continue
            if status == 429:
                raise ZoomRateLimitError("Limite de consultas ao Zoom atingido.")
            if code == "4711" and operation in REPORT_SCOPES:
                level = "master" if self.target.target_account_id else "admin"
                reason = f"Confira o escopo report:read:{REPORT_SCOPES[operation]}:{level} no Zoom Marketplace."
            elif status in (401, 403) or code == "200":
                reason = "Confira os escopos do aplicativo, a licença e a conta de origem."
            else:
                reason = "Confira se os dados estão disponíveis para esta operação."
            raise ZoomError(f"{self.target.alias}: {operation} falhou (HTTP {status or 'rede'}, Zoom {code}). {reason}")

    def iter_items(self, path, params, item_key, *, operation):
        query = dict(params)
        seen = set()
        while True:
            payload = self.get_json(path, query, operation=operation)
            items = payload.get(item_key)
            if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
                raise ZoomError(f"{self.target.alias}: coleção inválida em {operation}.")
            yield from items
            token = payload.get("next_page_token", "")
            if token == "":
                return
            if not isinstance(token, str) or token in seen:
                raise ZoomError(f"{self.target.alias}: paginação inválida em {operation}.")
            seen.add(token)
            query["next_page_token"] = token
