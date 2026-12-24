"""Config loading and validation."""
import json

from .detect import normalize

DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_RUNS = 3
MAX_RUNS = 50


class ConfigError(ValueError):
    """Bad user input in the config file."""


def _entity(raw, label):
    if not isinstance(raw, dict):
        raise ConfigError("%s must be an object with name, aliases, domain" % label)
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ConfigError("%s needs a non-empty 'name'" % label)
    aliases = raw.get("aliases", [])
    if not isinstance(aliases, list) or not all(isinstance(a, str) and a.strip() for a in aliases):
        raise ConfigError("%s 'aliases' must be a list of non-empty strings" % label)
    domain = raw.get("domain", "")
    if domain is None:
        domain = ""
    if not isinstance(domain, str):
        raise ConfigError("%s 'domain' must be a string" % label)
    cs = raw.get("case_sensitive", False)
    if not isinstance(cs, bool):
        raise ConfigError("%s 'case_sensitive' must be true or false" % label)
    return {"name": name.strip(), "aliases": [a.strip() for a in aliases], "domain": domain.strip(),
            "case_sensitive": cs}


def _key(text):
    return normalize(text).casefold()


def parse_config(data):
    if not isinstance(data, dict):
        raise ConfigError("config must be a JSON object")
    brand = _entity(data.get("brand"), "brand")
    comps_raw = data.get("competitors", [])
    if not isinstance(comps_raw, list):
        raise ConfigError("'competitors' must be a list")
    competitors = [_entity(c, "competitor #%d" % (i + 1)) for i, c in enumerate(comps_raw)]
    questions = data.get("questions")
    if (not isinstance(questions, list) or not questions
            or not all(isinstance(q, str) and q.strip() for q in questions)):
        raise ConfigError("'questions' must be a non-empty list of non-empty strings")
    runs = data.get("runs_per_question", DEFAULT_RUNS)
    if isinstance(runs, bool) or not isinstance(runs, int) or not 1 <= runs <= MAX_RUNS:
        raise ConfigError("'runs_per_question' must be an integer from 1 to %d" % MAX_RUNS)
    model = data.get("model", DEFAULT_MODEL)
    if not isinstance(model, str) or not model.strip():
        raise ConfigError("'model' must be a non-empty string")
    seen = {}
    for ent in [brand] + competitors:
        for term in [ent["name"]] + ent["aliases"]:
            k = _key(term)
            if k in seen:
                raise ConfigError("duplicate name or alias %r (already used by %r); names and aliases "
                                  "must be unique across brand and competitors, ignoring case"
                                  % (term, seen[k]))
            seen[k] = ent["name"]
    qseen = set()
    for q in questions:
        k = _key(q)
        if k in qseen:
            raise ConfigError("duplicate question %r" % q.strip())
        qseen.add(k)
    return {
        "brand": brand,
        "competitors": competitors,
        "questions": [q.strip() for q in questions],
        "runs_per_question": runs,
        "model": model.strip(),
    }


def load_config(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except OSError as exc:
        raise ConfigError("cannot read config %s: %s" % (path, exc.strerror or exc))
    except ValueError as exc:
        raise ConfigError("config %s is not valid JSON: %s" % (path, exc))
    return parse_config(data)
