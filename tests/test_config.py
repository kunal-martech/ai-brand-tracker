import json
import os
import unittest

from ai_brand_tracker.config import ConfigError, load_config, parse_config
from tests.helpers import CONFIG_DATA, tmpdir, write_config


def mutated(**kw):
    d = json.loads(json.dumps(CONFIG_DATA))
    d.update(kw)
    return d


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        d = mutated()
        del d["runs_per_question"]
        c = parse_config(d)
        self.assertEqual(c["runs_per_question"], 3)
        self.assertEqual(c["model"], "claude-sonnet-5-5")

    def test_load_ok(self):
        c = load_config(write_config(tmpdir(self)))
        self.assertEqual(c["brand"]["name"], "Hamper & Co")

    def test_bad_inputs(self):
        for bad in (mutated(brand={}), mutated(questions=[]), mutated(questions="q"),
                    mutated(runs_per_question=0), mutated(runs_per_question=True),
                    mutated(competitors="x"), mutated(model=""),
                    mutated(competitors=[{"name": "hamper & co"}])):
            with self.assertRaises(ConfigError):
                parse_config(bad)

    def test_not_object(self):
        with self.assertRaises(ConfigError):
            parse_config([])

    def test_missing_and_invalid_file(self):
        d = tmpdir(self)
        with self.assertRaises(ConfigError):
            load_config(os.path.join(d, "none.json"))
        p = os.path.join(d, "bad.json")
        with open(p, "w") as fh:
            fh.write("{oops")
        with self.assertRaises(ConfigError):
            load_config(p)

    def test_example_config_is_valid(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        c = load_config(os.path.join(root, "examples", "config.example.json"))
        self.assertEqual(c["brand"]["name"], "Hamper & Co")
