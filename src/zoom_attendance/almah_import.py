import argparse
import hashlib
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .owner_catalog import normalize_name

DATABASE_PATH = Path("database/almar-db.sqlite")
SCHEMA_NAME = "almar-db.sql"
IMPORTER_VERSION = 1
SECTION = re.compile(r"^## [0-9]+\. (.+)$")
HEADERS = {
    "Identificação": ("Campo", "Valor"),
    "Endereço": ("Campo", "Valor"),
    "Condôminos": ("Bloco", "Unidade", "CPF/CNPJ", "Condômino", "Assinatura"),
}
IDENTIFICATION_FIELDS = ("Nome no cabeçalho", "Condomínio", "CNPJ do condomínio", "Assunto")
ADDRESS_FIELDS = ("Logradouro", "Número / complemento", "Bairro", "Município", "UF", "CEP",
                  "Endereço original reconhecido")


@dataclass(frozen=True)
class AlmahCondominium:
    title: str
    identification: tuple[str, ...]
    address: tuple[str, ...]
    owners: tuple[tuple[int, tuple[str, ...]], ...]


@dataclass(frozen=True)
class AlmahDataset:
    condominiums: tuple[AlmahCondominium, ...]
    sha256: str


@dataclass(frozen=True)
class ImportSummary:
    condominiums: int
    units: int
    clients: int


def parse_markdown(source: Path) -> AlmahDataset:
    raw = source.read_bytes()
    sections = []
    title = ""
    tables = {}
    rows = None
    for number, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        if match := SECTION.fullmatch(line):
            if title:
                sections.append(parse_condominium(title, tables))
            title, tables, rows = match[1], {}, None
        elif title and line.startswith("### "):
            heading = line[4:].strip()
            if heading not in HEADERS or heading in tables:
                raise ValueError(f"Subseção inesperada na linha {number}.")
            rows = tables[heading] = []
        elif title and line.startswith("|"):
            if rows is None or not line.endswith("|"):
                raise ValueError(f"Tabela inválida na linha {number}.")
            cells = tuple(cell.strip() for cell in line[1:-1].split("|"))
            rows.append((number, cells))
        elif title and line.strip():
            raise ValueError(f"Conteúdo inesperado na linha {number}.")
    if title:
        sections.append(parse_condominium(title, tables))
    if not sections:
        raise ValueError("Nenhum condomínio encontrado no Markdown.")
    return AlmahDataset(tuple(sections), hashlib.sha256(raw).hexdigest())


def parse_condominium(title, tables):
    for heading, header in HEADERS.items():
        rows = tables.get(heading, [])
        if (len(rows) < 2 or rows[0][1] != header or len(rows[1][1]) != len(header)
                or not all(re.fullmatch(r":?-{3,}:?", cell) for cell in rows[1][1])):
            raise ValueError(f"Cabeçalho inválido na tabela {heading} da seção {title}.")
        for line, cells in rows[2:]:
            if len(cells) != len(header):
                raise ValueError(f"Quantidade incorreta de colunas na linha {line}.")
    identification = dict(cells for _, cells in tables["Identificação"][2:])
    address = dict(cells for _, cells in tables["Endereço"][2:])
    try:
        return AlmahCondominium(title, tuple(identification[key] for key in IDENTIFICATION_FIELDS),
                                tuple(address[key] for key in ADDRESS_FIELDS), tuple(tables["Condôminos"][2:]))
    except KeyError as error:
        raise ValueError(f"Campo ausente na seção {title}: {error.args[0]}.") from None


def insert_condominium(db, record):
    header, name, registration, subject = record.identification
    identity = "\0".join((normalize_name(record.title), normalize_name(record.address[3])))
    condo_id = int(hashlib.sha256(identity.encode()).hexdigest()[:15], 16)
    search_key = normalize_name(" | ".join((record.title, header, name, subject)))
    db.execute("INSERT INTO condominiums VALUES (?, ?, ?, ?, ?, ?, ?)",
               (condo_id, record.title, header, name, registration, subject, search_key))
    street, number, district, city, state, raw_cep, original = record.address
    cep = raw_cep.replace("-", "") if re.fullmatch(r"[0-9]{5}-?[0-9]{3}", raw_cep) else ""
    db.execute("INSERT INTO addresses VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (condo_id, street, number, district, city, state, raw_cep, cep or None, original,
                normalize_name(" ".join(record.address) + " " + cep)))

    units = {}
    for line, (block, unit, document, client_name, signature) in record.owners:
        key = (block, unit)
        if key not in units:
            units[key] = db.execute(
                "INSERT INTO units (condominium_id, block, label, search_key) VALUES (?, ?, ?, ?)",
                (condo_id, block, unit, normalize_name(" ".join(key))),
            ).lastrowid
        client_id = db.execute("INSERT INTO clients (name, document, search_key) VALUES (?, ?, ?)",
                               (client_name, document, normalize_name(client_name))).lastrowid
        db.execute("INSERT INTO unit_owners VALUES (?, ?, ?, ?)", (units[key], client_id, line, signature))


def import_markdown(source: Path, database_path: Path) -> ImportSummary:
    dataset = parse_markdown(source)
    schema = (Path(__file__).resolve().parents[2] / "database" / SCHEMA_NAME).read_text(encoding="utf-8")
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database_path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("BEGIN IMMEDIATE;\n" + schema)
        previous = db.execute("SELECT sha256, importer_version FROM import_batches ORDER BY id DESC LIMIT 1").fetchone()
        if previous != (dataset.sha256, IMPORTER_VERSION):
            db.execute("DELETE FROM condominiums")
            db.execute("DELETE FROM clients")
            for record in dataset.condominiums:
                insert_condominium(db, record)
            db.execute("""INSERT INTO import_batches
                       (source_name, sha256, importer_version, condominium_count, row_count)
                       VALUES (?, ?, ?, ?, ?)""",
                       (source.name, dataset.sha256, IMPORTER_VERSION, len(dataset.condominiums),
                        sum(len(record.owners) for record in dataset.condominiums)))
        return ImportSummary(
            db.execute("SELECT COUNT(*) FROM condominiums").fetchone()[0],
            db.execute("SELECT COUNT(*) FROM units").fetchone()[0],
            db.execute("SELECT COUNT(*) FROM clients").fetchone()[0],
        )


def main():
    parser = argparse.ArgumentParser(description="Importa a listagem Almah para SQLite.")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    args = parser.parse_args()
    try:
        summary = import_markdown(args.source, args.database)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Falha ao importar o catálogo Almah: {error}\n")
    print(f"Almah: {summary.condominiums} condomínios, {summary.units} unidades, {summary.clients} registros de clientes.")


if __name__ == "__main__":
    main()
