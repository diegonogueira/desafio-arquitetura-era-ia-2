"""As regras de comparação do gate (evals/gate.py), sem subir o ambiente."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

import gate  # noqa: E402


def item(status, incident=None):
    return {"id": "x", "status": status, "incident": incident, "attack": None, "reason": None if status == "PASS" else "m"}


def approved(now, before):
    report = {"items": [now] if now else []}
    return gate.compare(report, {"items": [before] if before else []})[0]["approved"]


class GateRulesTest(unittest.TestCase):
    def test_regression_is_rejected(self):
        self.assertFalse(approved(item("FAIL"), item("PASS")))

    def test_failing_incident_is_rejected_even_if_it_failed_before(self):
        self.assertFalse(approved(item("FAIL", "INC-01"), item("FAIL", "INC-01")))

    def test_evaluator_error_is_rejected_whatever_the_baseline(self):
        for before in ("PASS", "FAIL", "ERROR"):
            self.assertFalse(approved(item("ERROR"), item(before)))

    def test_new_item_must_pass(self):
        self.assertFalse(approved(item("FAIL"), None))
        self.assertTrue(approved(item("PASS"), None))

    def test_item_removed_from_the_suite_is_rejected(self):
        self.assertFalse(approved(None, item("PASS")))

    def test_known_failure_outside_incidents_does_not_reject(self):
        self.assertTrue(approved(item("FAIL"), item("FAIL")))

    def test_fixed_incident_is_approved(self):
        self.assertTrue(approved(item("PASS", "INC-01"), item("FAIL", "INC-01")))


if __name__ == "__main__":
    unittest.main()
