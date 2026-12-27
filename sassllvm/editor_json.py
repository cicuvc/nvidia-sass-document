"""Unambiguous JSON for agent requests, saved patches and execution cases."""
from __future__ import annotations

import json
import math


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _number(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"non-finite JSON number {text!r}")
    return value


def _depth(value, levels):
    if isinstance(value, (dict, list)):
        if not levels:
            raise ValueError("JSON nesting exceeds 64 levels")
        for item in value.values() if isinstance(value, dict) else value:
            _depth(item, levels - 1)


def loads(text):
    """Reject ambiguous inputs before evaluating any part of a request."""
    try:
        data = json.loads(text, object_pairs_hook=_object, parse_constant=_number, parse_float=_number)
    except RecursionError:
        raise ValueError("JSON nesting exceeds 64 levels") from None
    # Invalid preview candidates are echoed in the response. Leave ample
    # stack space to copy and encode them along with their diagnostics.
    _depth(data, 64)
    return data
