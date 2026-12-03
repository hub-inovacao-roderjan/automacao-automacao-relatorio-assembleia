CREATE TABLE IF NOT EXISTS import_batches (
    id INTEGER PRIMARY KEY,
    source_name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    importer_version INTEGER NOT NULL,
    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    condominium_count INTEGER NOT NULL,
    row_count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS condominiums (
    id INTEGER PRIMARY KEY,
    section_title TEXT NOT NULL,
    header_name TEXT NOT NULL,
    name TEXT NOT NULL,
    registration TEXT NOT NULL,
    subject TEXT NOT NULL,
    search_key TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS addresses (
    condominium_id INTEGER PRIMARY KEY REFERENCES condominiums(id) ON DELETE CASCADE,
    street TEXT NOT NULL,
    number_complement TEXT NOT NULL,
    district TEXT NOT NULL,
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    original_cep TEXT NOT NULL,
    cep TEXT,
    original_address TEXT NOT NULL,
    search_key TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS units (
    id INTEGER PRIMARY KEY,
    condominium_id INTEGER NOT NULL REFERENCES condominiums(id) ON DELETE CASCADE,
    block TEXT NOT NULL,
    label TEXT NOT NULL,
    search_key TEXT NOT NULL,
    UNIQUE (condominium_id, block, label)
);

CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    document TEXT NOT NULL,
    search_key TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS unit_owners (
    unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
    client_id INTEGER PRIMARY KEY REFERENCES clients(id) ON DELETE CASCADE,
    source_line INTEGER NOT NULL UNIQUE,
    signature TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS unit_owners_by_unit ON unit_owners(unit_id);
