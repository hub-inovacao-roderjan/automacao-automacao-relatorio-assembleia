import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from dotenv import dotenv_values

HOSTS = tuple(f"adm{number:02}@roderjan.com.br" for number in range(1, 7))


@dataclass(frozen=True)
class Credentials:
    account_id: str = field(repr=False)
    client_id: str = field(repr=False)
    client_secret: str = field(repr=False)


@dataclass(frozen=True)
class AccountTarget:
    alias: str
    hosts: tuple[str, ...]
    credentials: Credentials = field(repr=False)
    target_account_id: str | None = field(default=None, repr=False)
    host_ids: Mapping[str, str] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class Settings:
    targets: tuple[AccountTarget, ...]
    catalog_path: Path
    output_dir: Path
    owners_dsn: str = ""


def load_company_config(root: Path) -> dict:
    path = root / "config" / "condominios.local.toml"
    return tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def load_company_aliases(root: Path) -> dict[str, str]:
    aliases = load_company_config(root).get("aliases", {})
    if not isinstance(aliases, dict) or not all(
        name.strip() and isinstance(code, str) and re.fullmatch(r"[0-9]{1,3}", code)
        for name, code in aliases.items()
    ):
        raise ValueError("Use aliases com nomes e códigos de condomínio como texto no TOML.")
    return aliases


def load_settings(root: Path, environment: Mapping[str, str] | None = None) -> Settings:
    file_values = dotenv_values(root / ".env", interpolate=environment is None)
    values = {**file_values, **(os.environ if environment is None else environment)}
    path = root / "config" / "zoom.local.toml"
    profiles = (
        tomllib.loads(path.read_text(encoding="utf-8")).get("accounts")
        if path.is_file()
        else [{"alias": "organizacao", "hosts": HOSTS}]
    )
    if not isinstance(profiles, list) or not profiles:
        raise ValueError("Configure pelo menos um perfil em config/zoom.local.toml.")
    targets = []
    aliases = set()
    covered = set()
    for profile in profiles:
        if not isinstance(profile, dict):
            raise ValueError("Perfil Zoom inválido em zoom.local.toml.")
        alias = profile.get("alias", "")
        prefix = profile.get("env_prefix", "ZOOM")
        mode = profile.get("mode", "direct")
        if not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]+", value) for value in (alias, prefix)):
            raise ValueError("Alias ou prefixo de perfil inválido.")
        if alias in aliases:
            raise ValueError("Alias de perfil duplicado.")
        target_id = profile.get("target_account_id")
        if mode not in ("direct", "master") or (mode == "master") != bool(target_id):
            raise ValueError(f"Perfil {alias}: use mode=master com target_account_id, ou mode=direct.")
        if target_id is not None and (
            not isinstance(target_id, str) or not re.fullmatch(r"[A-Za-z0-9_=-]+", target_id)
        ):
            raise ValueError(f"Identificador de conta inválido em {alias}.")
        raw_hosts = profile.get("hosts", ())
        if not isinstance(raw_hosts, (list, tuple)) or not all(isinstance(host, str) for host in raw_hosts):
            raise ValueError(f"Lista de anfitriões inválida em {alias}.")
        hosts = tuple(host.strip().lower() for host in raw_hosts)
        if not hosts or len(set(hosts)) != len(hosts) or set(hosts) - set(HOSTS) or covered.intersection(hosts):
            raise ValueError(f"Anfitrião desconhecido ou duplicado no perfil {alias}.")
        host_ids = profile.get("host_ids", {})
        if not isinstance(host_ids, dict) or not all(email in hosts for email in host_ids.values()):
            raise ValueError(f"Mapeamento de anfitriões inválido em {alias}.")
        keys = [f"{prefix}_{suffix}" for suffix in ("ACCOUNT_ID", "CLIENT_ID", "CLIENT_SECRET")]
        missing = [key for key in keys if not values.get(key)]
        if missing:
            raise ValueError(f"Credenciais ausentes em {alias}: {', '.join(missing)}.")
        credentials = Credentials(*(values[key] for key in keys))
        targets.append(AccountTarget(alias, hosts, credentials, target_id, host_ids))
        covered.update(hosts)
        aliases.add(alias)
    if covered != set(HOSTS):
        raise ValueError("O mapeamento precisa incluir os seis anfitriões.")
    return Settings(
        tuple(targets), root / "data/local/owners.csv", root / "output/teste",
        (values.get("OWNERS_ODBC_DSN") or "").strip(),
    )
