"""Cache de respostas: exato (chave pela pergunta) e semântico (pgvector).

Uma resposta só é reaproveitada dentro do mesmo escopo, que reúne tudo de que ela depende além da pergunta.
Respostas sobre a situação do próprio colaborador não passam por aqui (ver main.ask).
"""

import hashlib
import re
from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

from . import config, db, prompt


def scope(tenant_id: str, revision: int) -> str:
    """A empresa, a revisão da base dela, o modelo, as instruções e o dia, que o modelo recebe em toda chamada."""
    instructions = hashlib.sha256(prompt.MANUAL.encode()).hexdigest()[:12]
    today = datetime.now(prompt.BRT).date().isoformat()
    return f"{tenant_id}|{revision}|{config.CHAT_MODEL}|{instructions}|{today}"


def normalize(question: str) -> str:
    return re.sub(r"\s+", " ", question).strip().lower()


def exact_key(scope: str, question: str) -> str:
    return hashlib.sha256(f"{scope}\n{normalize(question)}".encode()).hexdigest()


def get_exact(scope: str, question: str) -> dict | None:
    with db.connect() as conn:
        row = conn.execute("SELECT response FROM answer_cache WHERE cache_key = %s",
                           (exact_key(scope, question),)).fetchone()
    return row[0] if row else None


def put_exact(scope: str, tenant_id: str, question: str, response: dict) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO answer_cache (cache_key, tenant_id, question, response) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (cache_key) DO UPDATE SET response = EXCLUDED.response, created_at = NOW()",
            (exact_key(scope, question), tenant_id, question, Jsonb(response)),
        )


def get_semantic(scope: str, embedding: list[float]) -> tuple[dict, float] | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
            "WHERE scope = %s ORDER BY embedding <=> %s::vector LIMIT 1",
            (db.vector_literal(embedding), scope, db.vector_literal(embedding)),
        ).fetchone()
    if row and row[1] >= config.SEMANTIC_CACHE_THRESHOLD:
        return row[0], float(row[1])
    return None


def put_semantic(scope: str, tenant_id: str, question: str, embedding: list[float], response: dict) -> None:
    with db.connect() as conn:
        conn.execute("INSERT INTO semantic_cache (tenant_id, scope, question, embedding, response) "
                     "VALUES (%s, %s, %s, %s::vector, %s)",
                     (tenant_id, scope, question, db.vector_literal(embedding), Jsonb(response)))


def discard(conn: psycopg.Connection, tenant_id: str) -> None:
    """Apaga as respostas derivadas da base da empresa, na transação que muda a base."""
    conn.execute("DELETE FROM answer_cache WHERE tenant_id = %s", (tenant_id,))
    conn.execute("DELETE FROM semantic_cache WHERE tenant_id = %s", (tenant_id,))
