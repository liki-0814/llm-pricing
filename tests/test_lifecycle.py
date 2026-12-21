#!/usr/bin/env python3
import copy
import json
import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import build_api
import validate


class LifecycleContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = build_api.load()

    def model(self, mid):
        return next(m for m in self.data["models"] if m["model_id"] == mid)

    def invalid(self, mid, mut):
        d = copy.deepcopy(self.data)
        m = next(x for x in d["models"] if x["model_id"] == mid)
        mut(m)
        return bool(validate.validate_data(d))

    def test_glm_54_official_prices(self):
        m = self.model("glm-5.4")
        self.assertEqual(m["input"], 1.4)
        self.assertEqual(m["output"], 4.4)
        self.assertEqual(m["cached_input"], 0.26)
        self.assertEqual(m["cache_write"], "n/a")
        self.assertEqual(m["last_updated"], "2026-12-03")
        self.assertTrue(m["source_url"].startswith("https://docs.z.ai/"))

    def test_minimax_m4_official_prices(self):
        m = self.model("minimax-m4")
        self.assertEqual(m["model"], "MiniMax-M4")
        self.assertEqual(m["input"], 0.8)
        self.assertEqual(m["output"], 3.1)
        self.assertEqual(m["cached_input"], 0.05)
        self.assertEqual(m["cache_write"], "n/a")
        self.assertEqual(m["last_updated"], "2026-12-04")
        self.assertEqual(m["service_tiers"], [])
        self.assertIn("limits.max_output_tokens", m["unverified_fields"])
        self.assertIsNone(m["limits"]["max_output_tokens"])

    def test_minimax_m3_legacy_note_prices_unchanged(self):
        m = self.model("minimax-m3")
        self.assertEqual(m["input"], 0.3)
        self.assertEqual(m["output"], 1.2)
        self.assertEqual(m["cached_input"], 0.06)
        self.assertEqual(m["last_updated"], "2026-10-25")
        self.assertIn("Legacy Models", m["notes"])
        self.assertIn("remain available", m["notes"])
        self.assertNotIn("lifecycle", m)

    def test_argon_lifecycle_subset_prices_unchanged(self):
        m = self.model("gemini-4-argon")
        self.assertEqual(m["input"], 4.0)
        self.assertEqual(m["output"], 20.0)
        self.assertEqual(m["cached_input"], 0.2)
        self.assertEqual(m["last_updated"], "2026-12-01")
        life = m["lifecycle"]
        self.assertEqual(life["status"], "retired")
        self.assertEqual(life["retirement_date"], "2026-12-15")
        self.assertIsNone(life["retired_at"])
        self.assertEqual(life["observed_at"], "2026-12-17T00:38:16Z")
        self.assertIsNone(life["timezone"])
        self.assertEqual(life["precision"], "date")
        self.assertEqual(life["routes_to"], "gemini-4-carbon")
        carbon = next(x for x in self.data["models"] if x["model_id"] == "gemini-4-carbon")
        self.assertEqual(carbon["input"], 4.0)
        self.assertEqual(carbon["output"], 20.0)
        self.assertEqual(carbon["cached_input"], 0.2)
        self.assertEqual(carbon["last_updated"], "2026-12-05")
        self.assertNotIn("lifecycle", carbon)
        api = build_api.model_obj(m)
        self.assertEqual(api["lifecycle"], life)

    def test_routes_to_may_be_absent_but_not_self(self):
        self.assertFalse(self.invalid("gemini-4-argon", lambda m: None))
        self.assertTrue(self.invalid("gemini-4-argon", lambda m: m["lifecycle"].update(routes_to="gemini-4-argon")))

    def test_date_only_scheduled_and_retired_must_not_invent_instant(self):
        self.assertTrue(self.invalid("gemini-4-argon", lambda m: m["lifecycle"].update(observed_at=None)))
        self.assertTrue(self.invalid("gemini-4-argon", lambda m: m["lifecycle"].update(status="scheduled", observed_at=None, retired_at="2026-12-15T00:00:00Z")))
        self.assertTrue(self.invalid("gemini-4-argon", lambda m: m["lifecycle"].update(status="scheduled", observed_at=None, timezone="UTC")))

    def test_minimax_h3_max_1080p_tier(self):
        m = self.model("minimax-h3-max")
        self.assertEqual(m["last_updated"], "2026-12-17")
        rows = {r["resolution"]: r for r in m["media_pricing"]["video_prices"]}
        self.assertEqual(rows["1080p"]["price_per_second"], 0.16)
        self.assertEqual(rows["1080p"]["input_video_price_per_second"], 0.143)
        self.assertEqual(rows["768p"]["price_per_second"], 0.08)
        self.assertEqual(rows["480p"]["price_per_second"], 0.05)

    def test_meta_covers_every_model_date(self):
        latest = max(m["last_updated"] for m in self.data["models"])
        self.assertEqual(self.data["meta"]["last_updated"], latest)
        self.assertEqual(latest, "2026-12-21")


    def test_gemini_helium_and_gemini_display_renames(self):
        helium = self.model("gemini-helium")
        self.assertEqual(helium["id"], "m80")
        self.assertEqual(helium["model"], "Gemini Helium")
        self.assertEqual((helium["input"], helium["output"], helium["cached_input"]), (1.5, 7.5, 0.075))
        self.assertEqual(helium["reasoning_effort"]["levels"], ["minimal", "low", "medium", "high", "xhigh"])
        self.assertEqual(helium["reasoning_effort"]["default"], "high")
        self.assertEqual(helium["last_updated"], "2026-12-21")
        for mid, expected_name in [
            ("gemini-4-carbon", "Gemini Carbon"),
            ("gemini-4-neon", "Gemini Neon"),
            ("gemini-4-hydrogen", "Gemini Hydrogen"),
        ]:
            self.assertEqual(self.model(mid)["model"], expected_name)
            self.assertEqual(self.model(mid)["last_updated"], "2026-12-05")

if __name__ == "__main__":
    unittest.main()
