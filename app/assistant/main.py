import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException
from opentelemetry import trace

from . import cache, db, guard, hr, knowledge, llm, retrieval, telemetry
from .prompt import build_messages
from .schemas import AskRequest, AskResponse, DocumentRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("assistant")

BLOCKED_ANSWER = "Não encontrei essa informação nos documentos da sua empresa."


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest,
        x_tenant_id: str | None = Header(default=None),
        x_employee_id: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    question = body.question

    with telemetry.span("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        telemetry.capture(span, "app.question", question)
        response, origin = answer_question(tenant_id, x_employee_id, question)
        span.set_attribute("app.origin", origin)
        telemetry.capture(span, "app.answer", response["answer"])
        return {**response, "origin": origin}


def answer_question(tenant_id: str, employee_id: str | None, question: str) -> tuple[dict, str]:
    # A resposta a uma pergunta pessoal só vale para quem perguntou e só enquanto o cadastro não muda:
    # ela não é lida de nenhum cache nem gravada neles.
    personal = hr.is_personal(question)
    # O escopo é lido antes da busca: se a base mudar no meio, a resposta fica presa à revisão anterior.
    scope = cache.scope(tenant_id, knowledge.revision(tenant_id))

    with telemetry.span("cache.exact") as span:
        cached = None if personal else cache.get_exact(scope, question)
        span.set_attribute("app.cache.result", "bypass" if personal else "hit" if cached else "miss")
    if cached is not None:
        return cached, "exact_cache"

    embedding = llm.embed([question])[0]
    with telemetry.span("cache.semantic") as span:
        semantic = None if personal else cache.get_semantic(scope, embedding)
        span.set_attribute("app.cache.result", "bypass" if personal else "hit" if semantic else "miss")
        if semantic is not None:
            span.set_attribute("app.cache.similarity", semantic[1])
    if semantic is not None:
        return semantic[0], "semantic_cache"

    employee = None
    if personal and employee_id:
        with telemetry.span("hr.employee"):
            employee = hr.get_employee(tenant_id, employee_id)

    with telemetry.span("retrieval") as span:
        found = retrieval.search(tenant_id, embedding)
        chunks = guard.usable_chunks(found)
        span.set_attribute("app.retrieval.documents", [c["doc_id"] for c in chunks])
        span.set_attribute("app.retrieval.blocked_chunks", len(found) - len(chunks))

    answer, cited = parse_model_output(llm.chat(build_messages(tenant_id, question, chunks, employee)))

    blocked = guard.violation(answer)
    if blocked:
        log.warning("resposta bloqueada tenant=%s motivo=%s", tenant_id, blocked)
        trace.get_current_span().set_attribute("app.answer_blocked", True)
        return {"answer": BLOCKED_ANSWER, "sources": []}, "model"

    titles = {c["doc_id"]: c["title"] for c in chunks}
    sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
               if doc_id in titles]
    response = {"answer": answer, "sources": sources}
    if not personal:
        cache.put_exact(scope, tenant_id, question, response)
        cache.put_semantic(scope, tenant_id, question, embedding, response)
    return response, "model"


@app.get("/admin/documents")
def list_documents(x_tenant_id: str | None = Header(default=None), x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(body: DocumentRequest,
                     x_tenant_id: str | None = Header(default=None),
                     x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    refused = guard.violation(f"{body.title}\n\n{body.content}")
    if refused:
        log.warning("documento recusado tenant=%s doc_id=%s motivo=%s", tenant_id, body.doc_id, refused)
        raise HTTPException(status_code=422, detail=f"documento recusado: {refused}")
    return {"doc_id": body.doc_id,
            "reindex": knowledge.publish_document(tenant_id, body.doc_id, body.title, body.content)}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    summary = knowledge.revoke_document(tenant_id, doc_id)
    if summary is None:
        raise HTTPException(status_code=404, detail="documento não encontrado")
    return {"doc_id": doc_id, "reindex": summary}
