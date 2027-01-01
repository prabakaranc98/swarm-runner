"""Strict decoding for model decisions whose fields affect recorded outcomes."""
import json


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Ambiguous reply")
    return fields


def string_fields(text: str, keys: set[str]) -> dict[str, str] | None:
    try:
        row = json.loads(text, object_pairs_hook=_unique_fields)
        if isinstance(row, dict) and row.keys() == keys:
            for value in row.values():
                if not isinstance(value, str) or not value.strip():
                    return None
                value.encode("utf-8")
            return row
    except (ValueError, RecursionError):
        pass
    return None
