"""SQLite engine with WAL, plus upsert of unified records into the six tables."""
from __future__ import annotations

import os

from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Author, Base, Paper, PaperAuthor, PaperSource
from app.schemas import PaperRecord
from app.services.dedup import normalize_doi, normalize_title


def make_engine(database_url: str):
    if database_url.startswith("sqlite:///"):
        path = database_url[len("sqlite:///"):]
        if path and path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    engine = create_engine(database_url, future=True)
    if database_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _wal(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


# Columns added after WO-001. create_all does not alter existing tables,
# so init_db adds any of these that an older database is missing.
_ADDED_COLUMNS = {
    "download_tasks": {
        "source_url": "TEXT",
        "file_id": "INTEGER REFERENCES paper_files(id)",
        "next_attempt_at": "DATETIME",
    },
}


def _migrate(engine) -> None:
    inspector = inspect(engine)
    with engine.begin() as connection:
        for table, columns in _ADDED_COLUMNS.items():
            if not inspector.has_table(table):
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing:
                    connection.execute(
                        text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                    )


def init_db(engine) -> sessionmaker:
    Base.metadata.create_all(engine)
    _migrate(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _find_paper(session: Session, record: PaperRecord) -> Paper | None:
    doi = normalize_doi(record.doi)
    if doi:
        paper = session.scalar(select(Paper).where(Paper.doi == doi))
        if paper:
            return paper
    if record.arxiv_id:
        paper = session.scalar(select(Paper).where(Paper.arxiv_id == record.arxiv_id))
        if paper:
            return paper
    title_key = normalize_title(record.title)
    if title_key:
        return session.scalar(
            select(Paper).where(Paper.normalized_title == title_key)
        )
    return None


def upsert_record(session: Session, record: PaperRecord) -> Paper:
    paper = _find_paper(session, record)
    if paper is None:
        paper = Paper(
            title=record.title,
            normalized_title=normalize_title(record.title),
        )
        session.add(paper)
        session.flush()
    paper.doi = paper.doi or normalize_doi(record.doi)
    paper.arxiv_id = paper.arxiv_id or record.arxiv_id
    if len(record.abstract or "") > len(paper.abstract or ""):
        paper.abstract = record.abstract
    paper.year = paper.year or record.year
    if paper.is_open_access is None or record.is_open_access:
        paper.is_open_access = (
            record.is_open_access
            if record.is_open_access is not None
            else paper.is_open_access
        )
    paper.license = paper.license or record.license
    paper.pdf_url = paper.pdf_url or record.pdf_url

    existing_author_ids = {link.author_id for link in paper.authors}
    for position, name in enumerate(record.authors):
        author = session.scalar(select(Author).where(Author.name == name))
        if author is None:
            author = Author(name=name)
            session.add(author)
            session.flush()
        if author.id not in existing_author_ids:
            session.add(
                PaperAuthor(paper_id=paper.id, author_id=author.id, position=position)
            )
            existing_author_ids.add(author.id)

    existing_sources = {row.source for row in paper.sources}
    for name in record.sources:
        if name not in existing_sources:
            session.add(
                PaperSource(
                    paper_id=paper.id,
                    source=name,
                    url=record.landing_url if name == record.source else None,
                    license=record.license if name == record.source else None,
                )
            )
    session.commit()
    record.id = paper.id
    return paper
