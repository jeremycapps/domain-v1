from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from collections.abc import Mapping, Sequence
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel


class CanonicalizationError(ValueError):
    pass


def _decimal_text(value: Decimal) -> str:
    if not value.is_finite():
        raise CanonicalizationError("non-finite decimals are forbidden")
    normalized_decimal = value.normalize()
    text = format(normalized_decimal, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def encode_typed_json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return {"$decimal": _decimal_text(value)}
    if isinstance(value, Mapping):
        return {key: encode_typed_json(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(
        value, (str, bytes, bytearray)
    ):
        return [encode_typed_json(item) for item in value]
    return value


def decode_typed_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        if set(value) == {"$decimal"}:
            encoded = value["$decimal"]
            if not isinstance(encoded, str):
                raise CanonicalizationError("typed decimal must contain a string")
            try:
                decimal = Decimal(encoded)
            except Exception as exc:
                raise CanonicalizationError("typed decimal is invalid") from exc
            if not decimal.is_finite():
                raise CanonicalizationError("non-finite decimals are forbidden")
            return decimal
        return {key: decode_typed_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [decode_typed_json(item) for item in value]
    if isinstance(value, tuple):
        return tuple(decode_typed_json(item) for item in value)
    return value


def _normalize(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return _normalize(value.model_dump(mode="json", exclude_none=False))
    if isinstance(value, Enum):
        return _normalize(value.value)
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CanonicalizationError("non-finite floats are forbidden")
        raise CanonicalizationError("binary floats are forbidden in hash-critical content")
    if isinstance(value, Decimal):
        return {"$decimal": _decimal_text(value)}
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value.replace("\r\n", "\n").replace("\r", "\n"))
    if isinstance(value, Path):
        raise CanonicalizationError("platform-dependent paths are forbidden")
    if isinstance(value, (set, frozenset)):
        raise CanonicalizationError("unordered collections are forbidden")
    if isinstance(value, Mapping):
        normalized_map: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalizationError("canonical object keys must be strings")
            normalized_map[unicodedata.normalize("NFC", key)] = _normalize(item)
        return {key: normalized_map[key] for key in sorted(normalized_map)}
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        return [_normalize(item) for item in value]
    raise CanonicalizationError(f"unsupported hash-critical type: {type(value).__name__}")


def canonicalize(value: Any) -> bytes:
    return json.dumps(
        _normalize(value),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def content_hash(value: Any) -> str:
    return hashlib.sha256(canonicalize(value)).hexdigest()


def verify_hash(value: Any, expected_hash: str) -> None:
    actual = content_hash(value)
    if actual != expected_hash:
        raise CanonicalizationError(f"hash mismatch: expected {expected_hash}, got {actual}")
