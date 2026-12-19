"""Every example in data/sample_calls.json must reproduce exactly.

Exception: search_faqs. The sample's own note says only the first entry is checked
and extra relevant entries may follow.
"""
import json

from helpers import DATA, ToolTestCase

SAMPLES = json.load(open(DATA / "sample_calls.json"))


class SampleCalls(ToolTestCase):
    def test_all_samples(self):
        for sample in SAMPLES:
            with self.subTest(tool=sample["tool"]):
                req = sample["request"]
                got = self.call(sample["tool"], req["caller_id"], req["role"], **req["args"])
                want = sample["response"]
                if sample["tool"] == "search_faqs":
                    self.assertTrue(got["ok"])
                    self.assertEqual(got["data"]["results"][0], want["data"]["results"][0])
                else:
                    self.assertEqual(got, want)
