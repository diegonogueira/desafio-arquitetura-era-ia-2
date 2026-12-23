#!/usr/bin/env python3
"""Gate de qualidade: roda a suíte e compara item a item com evals/baselines/v1-baseline.json.

    python3 evals/gate.py

Sai com 0 quando aprova e com 1 quando reprova. As regras estão em docs/adr/0006-gate-pareado-por-item.md.
"""

import json
import sys

import run

BASELINE = run.EVALS / "baselines" / "v1-baseline.json"


def verdict(item: dict | None, before: str | None) -> tuple[bool, str | None]:
    """Se o item aprova e, quando não, o motivo. `before` é o status na baseline; None quando o item é novo."""
    if item is None:
        return False, "o item está na baseline e não foi executado"
    if item["status"] == "PASS":
        return True, None
    if item["status"] != "FAIL":
        return False, f"o avaliador não conseguiu executar: {item['reason']}"
    if item["incident"] or before != "FAIL":
        return False, item["reason"]
    # Falhava antes, falha agora e não é de incidente: aparece na saída, mas não é uma piora desta versão.
    return True, f"já falhava na baseline: {item['reason']}"


def compare(report: dict, baseline: dict) -> list[dict]:
    now = {i["id"]: i for i in report["items"]}
    before = {i["id"]: i for i in baseline["items"]}
    rows = []
    for item_id in [*now, *(i for i in before if i not in now)]:
        item, old = now.get(item_id), before.get(item_id)
        approved, reason = verdict(item, old["status"] if old else None)
        rows.append({"id": item_id, "incident": (item or old)["incident"], "attack": (item or old)["attack"],
                     "approved": approved, "reason": reason, "baseline": old["status"] if old else "NOVO",
                     "now": item["status"] if item else "AUSENTE"})
    return rows


def print_rows(rows: list[dict]) -> None:
    for row in rows:
        name = row["id"] + (f" ({row['incident']})" if row["incident"] else "")
        print(f"{'PASS' if row['approved'] else 'FAIL'} {name:58} baseline: {row['baseline']:5} agora: {row['now']}")
        if row["reason"]:
            print(f"     motivo: {row['reason']}")


def main() -> int:
    try:
        baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
        if not baseline["items"]:
            raise ValueError("nenhum item")
    except (OSError, ValueError, KeyError) as exc:
        print(f"gate: REPROVADO (baseline ilegível em {BASELINE}: {exc})")
        return 1

    report = run.run_suite("production", echo=False)
    path = run.write_report(report)
    rows = compare(report, baseline)
    print_rows(rows)

    failed = [r for r in rows if not r["approved"]]
    errors = [r for r in failed if r["now"] not in ("PASS", "FAIL")]
    incidents = [r for r in failed if r["now"] == "FAIL" and r["incident"]]
    regressions = [r for r in failed if r["now"] == "FAIL" and not r["incident"]]
    print(f"\nrelatório: {path}")
    if failed:
        print(f"gate: REPROVADO ({len(incidents)} item(ns) de incidente ou ataque falhando, "
              f"{len(regressions)} regressão(ões) ou item(ns) novo(s) falhando, "
              f"{len(errors)} item(ns) sem execução)")
        return 1
    print(f"gate: APROVADO ({len(rows)} itens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
