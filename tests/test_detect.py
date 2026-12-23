import unittest

from ai_brand_tracker.detect import analyse_answer, domain_pattern
from tests.helpers import BRAND, COMPS


def an(text, brand=BRAND, comps=COMPS):
    return analyse_answer(text, brand, comps)


class DetectTests(unittest.TestCase):
    def test_case_insensitive(self):
        self.assertTrue(an("try HAMPER & CO today")["brand_mentioned"])

    def test_alias_counts(self):
        r = an("I like HamperCo and Gift Nest.")
        self.assertEqual(r["mentions"]["Hamper & Co"]["position"], 1)
        self.assertIn("GiftNest", r["mentions"])

    def test_word_boundary_box_vs_boxjoy(self):
        r = an("BoxJoy is nice.")
        self.assertIn("BoxJoy", r["mentions"])
        self.assertNotIn("Box", r["mentions"])

    def test_box_alone_matches_box(self):
        r = an("Box ships fast.")
        self.assertIn("Box", r["mentions"])
        self.assertNotIn("BoxJoy", r["mentions"])

    def test_possessive(self):
        self.assertIn("BoxJoy", an("BoxJoy's hampers are good.")["mentions"])
        self.assertIn("GiftNest", an("GiftNest’s range")["mentions"])

    def test_no_match_inside_longer_word(self):
        self.assertFalse(an("Unhamperco things")["brand_mentioned"])

    def test_not_mentioned(self):
        r = an("Nothing relevant here.")
        self.assertFalse(r["brand_mentioned"])
        self.assertIsNone(r["brand_position"])
        self.assertIsNone(r["brand_sentiment"])

    def test_position_is_order_of_first_mention(self):
        r = an("GiftNest first, then BoxJoy, then Hamper & Co.")
        self.assertEqual([k for k, _ in sorted(r["mentions"].items(), key=lambda kv: kv[1]["position"])],
                         ["GiftNest", "BoxJoy", "Hamper & Co"])
        self.assertEqual(r["brand_position"], 3)

    def test_position_uses_first_mention_only(self):
        r = an("GiftNest. Hamper & Co. GiftNest again. Hamper & Co again.")
        self.assertEqual(r["brand_position"], 2)
        self.assertEqual(r["mentions"]["GiftNest"]["count"], 2)

    def test_sentiment_positive_negative_neutral(self):
        self.assertEqual(an("Hamper & Co is a reliable and popular choice.")["brand_sentiment"], "positive")
        self.assertEqual(an("Hamper & Co is expensive and unreliable.")["brand_sentiment"], "negative")
        self.assertEqual(an("Hamper & Co sells boxes.")["brand_sentiment"], "neutral")

    def test_sentiment_negation_flips(self):
        self.assertEqual(an("Hamper & Co is not reliable.")["brand_sentiment"], "negative")

    def test_sentiment_window_is_local(self):
        text = "Hamper & Co sells boxes." + " filler" * 40 + " The best option overall."
        self.assertEqual(an(text)["brand_sentiment"], "neutral")

    def test_citation_in_text_and_url(self):
        self.assertTrue(an("See https://www.hamperco.example/shop")["cited"])
        self.assertTrue(an("Visit hamperco.example for more")["cited"])

    def test_citation_not_lookalike(self):
        self.assertFalse(an("see nothamperco.example")["cited"])
        self.assertFalse(an("see hamperco.example.evil.com")["cited"])

    def test_citation_without_name_mention(self):
        brand = {"name": "Hamper & Co", "aliases": [], "domain": "hamperco.example"}
        r = analyse_answer("Source: https://hamperco.example/", brand, [])
        self.assertTrue(r["cited"])
        self.assertFalse(r["brand_mentioned"])

    def test_domain_pattern_normalises(self):
        self.assertIsNotNone(domain_pattern("https://WWW.Example.com/path").search("go to example.com"))
        self.assertIsNone(domain_pattern(""))

    def test_regex_metacharacters_in_names_are_literal(self):
        brand = {"name": "C++ (Gifts)", "aliases": [], "domain": ""}
        self.assertTrue(analyse_answer("We love C++ (Gifts) a lot", brand, [])["brand_mentioned"])
        self.assertFalse(analyse_answer("We love Cxx Gifts", brand, [])["brand_mentioned"])
