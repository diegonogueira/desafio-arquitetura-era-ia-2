"""Base de conhecimento de cada empresa: documentos publicados pelo RH, chunking e indexação."""

import hashlib
import logging
from pathlib import Path

import psycopg

from . import cache, config, db, guard, llm

log = logging.getLogger("assistant.knowledge")


def content_hash(title: str, content: str) -> str:
    return hashlib.sha256(f"{title}\n{content}".encode()).hexdigest()


def parse_markdown(text: str, fallback_title: str) -> tuple[str, str]:
    """Separa o front matter (só o campo title é lido) do corpo do documento."""
    title = fallback_title
    body = text
    if text.startswith("---\n"):
        header, _, body = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return title, body.strip()


def chunk(title: str, content: str) -> list[str]:
    title, content = guard.one_line(guard.visible_text(title)), guard.visible_text(content)
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in content.splitlines():
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif not line.startswith("# "):
            sections[-1][1].append(line)

    chunks = []
    for section, lines in sections:
        body = "\n".join(lines).strip()
        if not body:
            continue
        header = f"# {title} | {section}" if section else f"# {title}"
        current = ""
        for paragraph in body.split("\n\n"):
            if current and len(current) + len(paragraph) > config.CHUNK_MAX_CHARS:
                chunks.append(f"{header}\n{current.strip()}")
                current = ""
            current += paragraph + "\n\n"
        if current.strip():
            chunks.append(f"{header}\n{current.strip()}")
    return chunks


def revision(tenant_id: str) -> int:
    """Quantas vezes a base da empresa mudou. Só cresce, inclusive quando um documento volta a uma versão antiga."""
    with db.connect() as conn:
        row = conn.execute("SELECT revision FROM knowledge_revisions WHERE tenant_id = %s", (tenant_id,)).fetchone()
    return row[0] if row else 0


def _start_revision(conn: psycopg.Connection, tenant_id: str) -> None:
    """Abre a mudança da base. A linha fica travada até o commit, o que serializa as mudanças da empresa."""
    conn.execute("INSERT INTO knowledge_revisions (tenant_id, revision) VALUES (%s, 1) "
                 "ON CONFLICT (tenant_id) DO UPDATE SET revision = knowledge_revisions.revision + 1", (tenant_id,))
    cache.discard(conn, tenant_id)


def _upsert(conn: psycopg.Connection, tenant_id: str, doc_id: str, title: str, content: str) -> None:
    conn.execute(
        "INSERT INTO documents (tenant_id, doc_id, title, content, content_hash) VALUES (%s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, doc_id) DO UPDATE SET title = EXCLUDED.title, content = EXCLUDED.content, "
        "content_hash = EXCLUDED.content_hash, updated_at = NOW()",
        (tenant_id, doc_id, title, content, content_hash(title, content)),
    )


def publish_document(tenant_id: str, doc_id: str, title: str, content: str) -> dict:
    """Documento, índice, revisão e caches mudam juntos: ou tudo passa a valer, ou nada muda."""
    with db.connect() as conn, conn.transaction():
        _start_revision(conn, tenant_id)
        _upsert(conn, tenant_id, doc_id, title, content)
        return reindex(conn, tenant_id)


def revoke_document(tenant_id: str, doc_id: str) -> dict | None:
    """Remove o documento e tudo o que foi derivado dele. None quando o documento não existe."""
    with db.connect() as conn, conn.transaction():
        deleted = conn.execute("DELETE FROM documents WHERE tenant_id = %s AND doc_id = %s",
                               (tenant_id, doc_id)).rowcount
        if not deleted:
            return None
        _start_revision(conn, tenant_id)
        return reindex(conn, tenant_id)


def list_documents(tenant_id: str) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT doc_id, title, updated_at FROM documents WHERE tenant_id = %s ORDER BY doc_id",
                            (tenant_id,)).fetchall()
    return [{"doc_id": r[0], "title": r[1], "updated_at": r[2].isoformat()} for r in rows]


def reindex(conn: psycopg.Connection, tenant_id: str) -> dict:
    """Deixa o índice igual aos documentos da empresa: indexa os novos e os alterados, remove os que deixaram
    de existir e pula os que não mudaram."""
    documents = conn.execute("SELECT doc_id, title, content, content_hash FROM documents WHERE tenant_id = %s",
                             (tenant_id,)).fetchall()
    indexed = {r[0]: r[1] for r in conn.execute(
        "SELECT DISTINCT doc_id, doc_hash FROM chunks WHERE tenant_id = %s", (tenant_id,)).fetchall()}

    summary = {"indexed": [], "unchanged": [], "removed": sorted(set(indexed) - {d[0] for d in documents})}
    for doc_id in summary["removed"]:
        conn.execute("DELETE FROM chunks WHERE tenant_id = %s AND doc_id = %s", (tenant_id, doc_id))
    for doc_id, title, content, doc_hash in documents:
        if indexed.get(doc_id) == doc_hash:
            summary["unchanged"].append(doc_id)
            continue
        pieces = chunk(title, content)
        vectors = llm.embed(pieces) if pieces else []
        conn.execute("DELETE FROM chunks WHERE tenant_id = %s AND doc_id = %s", (tenant_id, doc_id))
        for ordinal, (text, vector) in enumerate(zip(pieces, vectors)):
            conn.execute(
                "INSERT INTO chunks (tenant_id, doc_id, doc_hash, ordinal, title, content, embedding) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s::vector)",
                (tenant_id, doc_id, doc_hash, ordinal, title, text, db.vector_literal(vector)),
            )
        summary["indexed"].append(doc_id)
    log.info("reindex tenant=%s indexed=%s unchanged=%s removed=%s",
             tenant_id, summary["indexed"], summary["unchanged"], summary["removed"])
    return summary


def seed() -> None:
    """Carrega a base inicial de cada empresa quando o banco está vazio."""
    with db.connect() as conn, conn.transaction():
        if conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] > 0:
            return
        base = Path(config.KNOWLEDGE_BASE_DIR)
        for tenant_dir in sorted(p for p in base.iterdir() if p.is_dir()):
            _start_revision(conn, tenant_dir.name)
            for path in sorted(tenant_dir.glob("*.md")):
                title, body = parse_markdown(path.read_text(encoding="utf-8"), path.stem)
                _upsert(conn, tenant_dir.name, path.stem, title, body)
            reindex(conn, tenant_dir.name)
