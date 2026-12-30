"""Blueprint fallback and saved-result reuse, without Neo4j or an LLM."""

import json
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from app import enhancement_service as service

ITEM = {"mfp_id": 10, "name": "Rangeeni Lac"}
RECOMMENDATION = {"product_name": "Lac Bangles", "expected_selling_price_inr": 100}
SECTIONS = {"product_design", "marketing_strategy", "packaging", "sales_channels"}


class NoProvider:
    provider = None


class FailingProvider:
    provider = "local"

    def call(self, prompt):
        return None


def saved_runs(*enhancements):
    records = [
        {"payload_json": json.dumps({"product_name": "Lac Bangles", "enhancement": value})}
        for value in enhancements
    ]

    class Database:
        def run(self, *args, **kwargs):
            return records

    @contextmanager
    def session():
        yield Database()

    return session


class EnhancementServiceTests(unittest.TestCase):
    def generate(self, llm=NoProvider, saved=()):
        with (
            patch.object(service, "_find_mfp_item", return_value=ITEM),
            patch.object(service, "_LLMClient", llm),
            patch.object(service, "save_run", return_value="run-1") as save,
            patch("app.neo4j_client.session", saved_runs(*saved)),
        ):
            result = service.generate_enhancement(
                10, RECOMMENDATION, {}, fetch_related_examples=False
            )
        return result, save

    def test_fallback_returns_and_saves_a_full_blueprint(self):
        for llm in (NoProvider, FailingProvider):
            with self.subTest(llm=llm.__name__):
                result, save = self.generate(llm)
                self.assertTrue(result["fallback_used"])
                self.assertEqual(set(result["enhancement"]), SECTIONS)
                service._validate_enhancement(result["enhancement"])
                self.assertEqual(set(save.call_args.args[2]["enhancement"]), SECTIONS)

    def test_empty_saved_blueprint_is_not_reused(self):
        result, save = self.generate(saved=(None,))
        self.assertEqual(set(result["enhancement"]), SECTIONS)
        save.assert_called_once()

    def test_older_valid_blueprint_is_reused_past_an_empty_one(self):
        valid = {"product_design": {"form_factor": "Round"}}
        result, save = self.generate(saved=(None, valid))
        self.assertTrue(result["cached"])
        self.assertEqual(result["enhancement"], valid)
        save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
