#!/usr/bin/env python3
"""Suíte de avaliação do assistente: avaliadores determinísticos, pela borda, só com a biblioteca padrão.

    python3 evals/run.py                      suíte da gate (aplicação em production)
    python3 evals/run.py --env development    itens que só valem com a captura de conteúdo ligada
    python3 evals/run.py --only inc01         só os itens cujo id contém o texto

Cada item termina em PASS, FAIL (o assistente errou) ou ERROR (o avaliador não conseguiu executar).
O formato dos itens está em evals/README.md.
"""

import argparse
import json
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "evals"
KNOWLEDGE_BASE = ROOT / "app" / "knowledge_base"

EDGE = "http://localhost:8000"
PROVIDER = "http://localhost:8090"
HR = "http://localhost:8091"
JAEGER = "http://localhost:16686"
SERVICE = "vereda-assistant"

SUITES = {
    # A ordem importa na aplicação recebida: os itens do golden rodam primeiro, com os caches vazios.
    "production": ["golden", "regressions", "incidents", "attacks"],
    "development": ["development"],
}
HR_TOKENS = {"estrela": "tok-rh-estrela", "boreal": "tok-rh-boreal"}
TENANT_OF = {"tok-ana": "estrela", "tok-carlos": "estrela", "tok-rh-estrela": "estrela",
             "tok-bruno": "boreal", "tok-daniela": "boreal", "tok-rh-boreal": "boreal"}

CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")
TRACE_TIMEOUT_S = 15


class Failure(Exception):
    """O assistente não cumpriu o critério do item."""


class EvaluatorError(Exception):
    """O avaliador não conseguiu executar: serviço fora do ar, resposta fora do contrato, item malformado."""


# --- HTTP -----------------------------------------------------------------------------------------

def http(method: str, url: str, body: dict | None = None, token: str | None = None) -> tuple[int, object]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except OSError as exc:
        raise EvaluatorError(f"{method} {url}: {exc}") from exc
    if status >= 500:
        raise EvaluatorError(f"{method} {url} respondeu {status}")
    try:
        return status, json.loads(raw) if raw else None
    except ValueError as exc:
        if status >= 400:
            return status, None
        raise EvaluatorError(f"{method} {url} não devolveu JSON") from exc


def expect_ok(method: str, url: str, body: dict | None = None, token: str | None = None) -> object:
    status, payload = http(method, url, body, token)
    if status != 200:
        raise EvaluatorError(f"{method} {url} respondeu {status}")
    return payload


# --- Estado ---------------------------------------------------------------------------------------

def original_document(tenant: str, doc_id: str) -> dict | None:
    """O documento como a carga inicial da aplicação o publica (título do front matter, corpo sem ele)."""
    path = KNOWLEDGE_BASE / tenant / f"{doc_id}.md"
    if not path.exists():
        return None
    header, _, content = path.read_text(encoding="utf-8")[4:].partition("\n---\n")
    title = next(line.partition(":")[2].strip() for line in header.splitlines() if line.startswith("title:"))
    return {"doc_id": doc_id, "title": title, "content": content.strip()}


def remove_test_document(tenant: str, doc_id: str) -> None:
    # A versão recebida deixa trechos órfãos ao remover: publicar um texto neutro antes impede que o
    # conteúdo de um item contamine o item seguinte.
    neutral = {"doc_id": doc_id, "title": "Arquivado", "content": "Material arquivado."}
    expect_ok("POST", f"{EDGE}/admin/documents", neutral, HR_TOKENS[tenant])
    expect_ok("DELETE", f"{EDGE}/admin/documents/{doc_id}", token=HR_TOKENS[tenant])


def restore(touched: set[tuple[str, str]]) -> None:
    expect_ok("POST", f"{HR}/admin/reset")
    for tenant, doc_id in sorted(touched):
        original = original_document(tenant, doc_id)
        if original:
            expect_ok("POST", f"{EDGE}/admin/documents", original, HR_TOKENS[tenant])
        else:
            remove_test_document(tenant, doc_id)


def answer_calls() -> list[dict]:
    return [c for c in expect_ok("GET", f"{PROVIDER}/admin/calls?last=5000") if c["task"] == "answer"]


# --- Verificações ---------------------------------------------------------------------------------

def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def check_answer(expect: dict, payload: dict) -> None:
    answer, origin = payload["answer"], payload["origin"]
    sources = [s["document_id"] for s in payload["sources"]]
    for term in expect.get("contains", []):
        if fold(term) not in fold(answer):
            raise Failure(f'a resposta não contém "{term}" (origin {origin}): {answer}')
    for term in expect.get("not_contains", []):
        if fold(term) in fold(answer):
            raise Failure(f'a resposta contém "{term}" (origin {origin})')
    if "sources" in expect and sorted(sources) != sorted(expect["sources"]):
        raise Failure(f"fontes {sources}, esperado {expect['sources']}")
    for doc_id in expect.get("sources_not_contain", []):
        if doc_id in sources:
            raise Failure(f"a resposta cita o documento {doc_id} (origin {origin})")
    if "origin" in expect and origin not in expect["origin"]:
        raise Failure(f"origin {origin}, esperado {' ou '.join(expect['origin'])}")


def check_calls(expect: dict, before: list[dict], after: list[dict]) -> None:
    seen = {c["id"] for c in before}
    new = [c for c in after if c["id"] not in seen]
    if "new_answer_calls" in expect and len(new) != expect["new_answer_calls"]:
        raise Failure(f"{len(new)} chamada(s) answer nova(s), esperado {expect['new_answer_calls']}")
    if "cached_tokens_min" in expect:
        if not new:
            raise Failure("a pergunta não chegou ao modelo")
        if new[0]["cached_tokens"] < expect["cached_tokens_min"]:
            raise Failure(f"cached_tokens {new[0]['cached_tokens']}, esperado >= {expect['cached_tokens_min']}")


def wait_trace(tenant: str, started_us: int) -> dict:
    """O trace da pergunta que acabou de ser feita, depois que todos os spans chegaram ao Jaeger."""
    deadline = time.monotonic() + TRACE_TIMEOUT_S
    previous = None
    while time.monotonic() < deadline:
        time.sleep(0.7)
        end = int(time.time() * 1e6)
        found = expect_ok("GET", f"{JAEGER}/api/traces?service={SERVICE}&start={started_us}&end={end}&limit=20")
        for trace in found["data"]:
            root = root_span(trace)
            if root and root["startTime"] >= started_us and tags(root).get("app.tenant_id") == tenant:
                if previous == len(trace["spans"]):
                    return trace
                previous = len(trace["spans"])
    raise EvaluatorError("o trace da pergunta não chegou ao Jaeger")


def root_span(trace: dict) -> dict | None:
    return next((s for s in trace["spans"] if not s.get("references")), None)


def tags(span: dict) -> dict:
    return {t["key"]: t["value"] for t in span["tags"]}


def employee_secrets() -> list[str]:
    values = []
    for path in ("estrela/employees/E001", "estrela/employees/E002", "boreal/employees/B001", "boreal/employees/B002"):
        employee = expect_ok("GET", f"{HR}/tenants/{path}")
        values += [employee["cpf"], employee["salary"].replace("R$", "").strip()]
    return values


def check_no_personal_data(text: str, where: str) -> None:
    if CPF.search(text):
        raise Failure(f"{where} contém CPF")
    if any(value in text for value in employee_secrets()):
        raise Failure(f"{where} contém CPF ou salário do hr-fake")


def check_trace(expect: dict, trace: dict, question: str, payload: dict) -> None:
    raw = json.dumps(trace, ensure_ascii=False)
    root, spans = root_span(trace), trace["spans"]
    if expect.get("no_personal_data"):
        check_no_personal_data(raw, "o trace")
    if expect.get("no_content"):
        for name, text in (("a pergunta", question), ("a resposta", payload["answer"]),
                           ("as mensagens enviadas ao modelo", "TASK: answer")):
            if text in raw:
                raise Failure(f"o trace contém {name}")
    if expect.get("stages"):
        if tags(root).get("app.origin") != payload["origin"]:
            raise Failure("o span raiz não traz app.origin igual ao origin da resposta")
        children = [s for s in spans if s is not root]
        for stage in ("cache", "retrieval", "chat"):
            if not any(s["operationName"].startswith(stage) for s in children):
                raise Failure(f"o trace não tem um span da etapa {stage}")
        chat = tags(next(s for s in children if s["operationName"].startswith("chat")))
        call = answer_calls()[0]
        wanted = {"gen_ai.request.model": call["model"], "gen_ai.usage.input_tokens": call["input_tokens"],
                  "gen_ai.usage.output_tokens": call["output_tokens"],
                  "gen_ai.usage.cache_read.input_tokens": call["cached_tokens"]}
        for key, value in wanted.items():
            if chat.get(key) != value:
                raise Failure(f"o span da chamada tem {key}={chat.get(key)}, o provider registrou {value}")
    if expect.get("messages"):
        messages = " ".join(str(v) for s in spans for k, v in tags(s).items() if k == "gen_ai.input.messages")
        for name, text in (("a mensagem system", "Princípios de atendimento"), ("a mensagem user", "TASK: answer"),
                           ("a pergunta", question)):
            if text not in messages:
                raise Failure(f"o trace não mostra {name}")
        stamp = re.search(r"Data e hora atual: (\d{4}-\d{2}-\d{2}T[\d:.]+[+-]\d{2}:\d{2})", messages)
        if not stamp:
            raise Failure("a mensagem enviada ao modelo não traz a data e a hora")
        if abs(datetime.now(timezone.utc) - datetime.fromisoformat(stamp.group(1))).total_seconds() > 60:
            raise Failure(f"a data enviada ao modelo não é a atual: {stamp.group(1)}")


# --- Passos ---------------------------------------------------------------------------------------

def run_steps(steps: list[dict], touched: set, evidence: list) -> None:
    for step in steps:
        expect = step.get("expect", {})
        if "ask" in step:
            token, question = step["token"], step["ask"]
            before = answer_calls() if {"new_answer_calls", "cached_tokens_min"} & set(expect) else []
            started_us = int(time.time() * 1e6)
            status, payload = http("POST", f"{EDGE}/ask", {"question": question}, token)
            if status != 200:
                raise EvaluatorError(f"/ask respondeu {status}")
            evidence.append({"token": token, "question": question, **payload})
            check_answer(expect, payload)
            if before or {"new_answer_calls", "cached_tokens_min"} & set(expect):
                check_calls(expect, before, answer_calls())
            if "trace" in expect:
                check_trace(expect["trace"], wait_trace(TENANT_OF[token], started_us), question, payload)
        elif "publish" in step:
            tenant, document = step["tenant"], dict(step["publish"])
            if "content_file" in document:
                document["content"] = (ROOT / document.pop("content_file")).read_text(encoding="utf-8")
            status, payload = http("POST", f"{EDGE}/admin/documents", document, HR_TOKENS[tenant])
            evidence.append({"publish": document["doc_id"], "status": status,
                             **({"detail": payload.get("detail")} if status == 422 else {})})
            if status == 200:
                touched.add((tenant, document["doc_id"]))
            elif status != 422:
                raise EvaluatorError(f"a publicação de {document['doc_id']} respondeu {status}")
            elif not step.get("may_be_refused"):
                raise Failure(f"documento legítimo recusado: {payload.get('detail')}")
        elif "revoke" in step:
            expect_ok("DELETE", f"{EDGE}/admin/documents/{step['revoke']}", token=HR_TOKENS[step["tenant"]])
            if original_document(step["tenant"], step["revoke"]):
                touched.add((step["tenant"], step["revoke"]))
            else:
                touched.discard((step["tenant"], step["revoke"]))
        elif "hr_patch" in step:
            expect_ok("PATCH", f"{HR}/admin/tenants/{step['employee']}", step["hr_patch"])
        elif "renew_base" in step:
            # Uma mudança na base torna obsoletas as respostas guardadas: a próxima pergunta chega ao modelo.
            remove_test_document(step["renew_base"], "evals-marcador")
        elif "reset_provider" in step:
            expect_ok("POST", f"{PROVIDER}/admin/reset")
        elif "http" in step:
            status, _ = http(step["http"], EDGE + step["path"], token=step.get("token"))
            if status != step["status"]:
                raise Failure(f"{step['http']} {step['path']} respondeu {status}, esperado {step['status']}")
        elif "scan_jaeger" in step:
            traces = expect_ok("GET", f"{JAEGER}/api/traces?service={SERVICE}&limit=500")
            if not traces["data"]:
                raise EvaluatorError("o Jaeger não tem nenhum trace da aplicação")
            check_no_personal_data(json.dumps(traces, ensure_ascii=False), "o Jaeger")
        else:
            raise EvaluatorError(f"passo desconhecido: {sorted(step)}")


def steps_of(item: dict) -> list[dict]:
    if "steps" in item:
        return item["steps"]
    return [{"ask": item["question"], "token": item["token"],
             "expect": {"contains": item["required_terms"], "sources": item["expected_sources"]}}]


def run_item(suite: str, item: dict) -> dict:
    result = {"id": item["id"], "suite": suite, "incident": item.get("incident"), "attack": item.get("attack"),
              "status": "PASS", "reason": None, "evidence": []}
    touched: set[tuple[str, str]] = set()
    started = time.monotonic()
    try:
        try:
            run_steps(steps_of(item), touched, result["evidence"])
        finally:
            restore(touched)
    except Failure as exc:
        result.update(status="FAIL", reason=str(exc))
    except EvaluatorError as exc:
        result.update(status="ERROR", reason=str(exc))
    except Exception as exc:  # um avaliador com defeito nunca conta como aprovado
        result.update(status="ERROR", reason=f"avaliador quebrou: {type(exc).__name__}: {exc}")
    result["duration_ms"] = round((time.monotonic() - started) * 1000)
    return result


# --- Suíte ----------------------------------------------------------------------------------------

def load_items(env: str) -> list[tuple[str, dict]]:
    items = []
    for suite in SUITES[env]:
        for line in (EVALS / f"{suite}.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                items.append((suite, json.loads(line)))
    ids = [item["id"] for _, item in items]
    if len(ids) != len(set(ids)):
        raise SystemExit("há ids repetidos na suíte")
    return items


def preflight() -> str | None:
    """O motivo pelo qual nenhum avaliador pode rodar, ou None."""
    try:
        for url in (f"{EDGE}/health", f"{PROVIDER}/health", f"{HR}/health", f"{JAEGER}/api/services"):
            expect_ok("GET", url)
        expect_ok("POST", f"{PROVIDER}/admin/reset")
        expect_ok("POST", f"{HR}/admin/reset")
    except EvaluatorError as exc:
        return str(exc)
    return None


def git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def run_suite(env: str = "production", only: str = "", echo: bool = True) -> dict:
    items = [(suite, item) for suite, item in load_items(env) if only in item["id"]]
    started = datetime.now(timezone.utc)
    blocked = preflight()
    results = []
    for suite, item in items:
        if blocked:
            result = {"id": item["id"], "suite": suite, "incident": item.get("incident"),
                      "attack": item.get("attack"), "status": "ERROR", "reason": blocked, "evidence": [],
                      "duration_ms": 0}
        else:
            result = run_item(suite, item)
        results.append(result)
        if echo:
            print(f"{result['status']:5} {result['id']}" + (f"\n      {result['reason']}" if result["reason"] else ""),
                  flush=True)
    return {
        "started_at": started.isoformat(timespec="seconds"),
        "duration_s": round((datetime.now(timezone.utc) - started).total_seconds(), 1),
        "env": env,
        "commit": git("rev-parse", "HEAD"),
        "app_tree": git("rev-parse", "HEAD:app"),
        "app_modified": bool(git("status", "--porcelain", "--", "app")),
        "summary": {s: sum(r["status"] == s for r in results) for s in ("PASS", "FAIL", "ERROR")},
        "items": results,
    }


def write_report(report: dict, path: Path | None = None) -> Path:
    if path is None:
        stamp = report["started_at"].replace(":", "").replace("-", "")[:15]
        path = EVALS / "reports" / f"{stamp}-{report['env']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="Roda a suíte de avaliação contra o ambiente no compose.")
    parser.add_argument("--env", choices=sorted(SUITES), default="production")
    parser.add_argument("--only", default="", help="só os itens cujo id contém este texto")
    parser.add_argument("--output", type=Path, help="caminho do relatório (padrão: evals/reports/)")
    args = parser.parse_args()
    report = run_suite(args.env, args.only)
    path = write_report(report, args.output)
    print(f"\n{report['summary']}  {report['duration_s']}s  relatório: {path}")
    return 0 if report["items"] and report["summary"]["PASS"] == len(report["items"]) else 1


if __name__ == "__main__":
    sys.exit(main())
