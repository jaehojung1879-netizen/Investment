"""The few JSON Schema keywords schema/site.json uses. The daily job installs only requirements.txt, which
sealed studies pin, so it cannot add a validator package. An unknown keyword raises instead of passing."""

import re

KNOWN = {
    "$schema", "$defs", "$ref", "type", "enum", "pattern", "minimum", "properties", "required", "additionalProperties",
    "items", "minItems", "maxItems", "anyOf", "oneOf", "if", "then", "else",
}  # fmt: skip
TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
}


def same(a, b):
    return type(a) is type(b) and a == b


def matches(value, rule, root):
    if set(rule) - KNOWN:
        raise ValueError(f"SCHEMA_KEYWORD {sorted(set(rule) - KNOWN)}")

    def ok(sub):
        return matches(value, sub, root)

    if "$ref" in rule and not ok(root["$defs"][rule["$ref"].removeprefix("#/$defs/")]):
        return False
    if "type" in rule and not TYPES[rule["type"]](value):
        return False
    if "enum" in rule and not any(same(value, x) for x in rule["enum"]):
        return False
    if "anyOf" in rule and not any(map(ok, rule["anyOf"])):
        return False
    if "oneOf" in rule and sum(map(ok, rule["oneOf"])) != 1:
        return False
    if "if" in rule and not ok(rule.get("then" if ok(rule["if"]) else "else", {})):
        return False
    if isinstance(value, str) and "pattern" in rule and not re.fullmatch(rule["pattern"].strip("^$"), value):
        return False
    if TYPES["number"](value) and "minimum" in rule and value < rule["minimum"]:
        return False
    if isinstance(value, list):
        if not rule.get("minItems", 0) <= len(value) <= rule.get("maxItems", len(value)):
            return False
        return all(matches(v, rule["items"], root) for v in value) if "items" in rule else True
    if isinstance(value, dict):
        props = rule.get("properties", {})
        if set(rule.get("required", [])) - set(value) or (rule.get("additionalProperties") is False and set(value) - set(props)):
            return False
        return all(matches(value[k], sub, root) for k, sub in props.items() if k in value)
    return True


def validate(value, schema, name=None):
    if not matches(value, schema["$defs"][name] if name else schema, schema):
        raise ValueError("SCHEMA")
