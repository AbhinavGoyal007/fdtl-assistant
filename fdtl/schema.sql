create extension if not exists vector;

-- One row per source file. A new version of a rule is a new document with its own id.
create table if not exists documents (
    id             text primary key,
    library        text not null,          -- dgca-car | dgca-order | parliament | government
    title          text not null,
    short_title    text not null,
    issuer         text not null,
    version_label  text,
    issued_on      date,
    in_force_from  date,
    in_force_to    date,                   -- null: in force as far as this corpus knows
    superseded_by  text,
    url            text not null,
    file_name      text not null,
    sha256         text not null,
    pipeline       text not null,          -- extraction/splitting/embedding version that produced the passages
    pages          int not null,
    ocr_pages      int not null default 0,
    notes          text,
    imported_at    timestamptz not null default now()
);

create table if not exists passages (
    id          text primary key,              -- <document id>:<seq>
    document_id text not null references documents(id) on delete cascade,
    seq         int not null,
    section     text,                          -- paragraph number such as 6.1.2, when the text has one
    heading     text,
    page_start  int not null,
    page_end    int not null,
    page_revision text,                        -- revision printed on the page(s), for amended documents
    text        text not null,
    ocr         boolean not null default false,
    tsv         tsvector generated always as (
                    setweight(to_tsvector('english', coalesce(heading, '')), 'B') ||
                    setweight(to_tsvector('english', text), 'D')
                ) stored,
    embedding   vector(768) not null
);

create index if not exists passages_tsv on passages using gin (tsv);
create index if not exists passages_embedding on passages using hnsw (embedding vector_cosine_ops);
create index if not exists passages_document on passages (document_id, seq);

-- Every import attempt, so a failed or repeated import is visible.
create table if not exists import_runs (
    id          bigserial primary key,
    document_id text not null,
    sha256      text not null,
    status      text not null,                 -- imported | skipped | failed
    passages    int,
    ocr_pages   int,
    error       text,
    started_at  timestamptz not null default now(),
    finished_at timestamptz
);
