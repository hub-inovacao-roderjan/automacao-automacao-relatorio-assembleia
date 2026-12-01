import logging
import time

import requests

from .config import Credentials

logger = logging.getLogger(__name__)


class ZoomError(RuntimeError):
    pass


def response_object(response: requests.Response) -> dict:
    try:
        payload = response.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def api_code(response: requests.Response) -> str:
    code = response_object(response).get("code")
    return str(code) if type(code) is int else "-"


class TokenProvider:
    def __init__(self, session: requests.Session, credentials: Credentials):
        self.session = session
        self.credentials = credentials
        self.token = None
        self.refresh_at = 0.0

    def get_token(self, *, force_refresh: bool = False) -> str:
        now = time.monotonic()
        if self.token and not force_refresh and now < self.refresh_at:
            return self.token
        try:
            response = self.session.post(
                "https://zoom.us/oauth/token",
                auth=(self.credentials.client_id, self.credentials.client_secret),
                data={"grant_type": "account_credentials", "account_id": self.credentials.account_id},
                timeout=20,
                allow_redirects=False,
            )
        except requests.RequestException:
            raise ZoomError("Falha de comunicação com o OAuth do Zoom.") from None
        payload = response_object(response)
        token = payload.get("access_token")
        lifetime = payload.get("expires_in")
        if response.status_code != 200:
            raise ZoomError(f"OAuth do Zoom recusado (HTTP {response.status_code}). Confira as credenciais e a ativação do aplicativo.")
        if not isinstance(token, str) or not token or type(lifetime) is not int or lifetime <= 0:
            raise ZoomError("Resposta de token inválida do Zoom.")
        self.token = token
        self.refresh_at = now + lifetime - min(60, lifetime / 2)
        logger.debug("Token OAuth obtido com validade de %d segundos", lifetime)
        return token
