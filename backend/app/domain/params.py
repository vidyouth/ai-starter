"""Validate caller-supplied query params against a QuerySpec (ARCHITECTURE section 6).

Pure and generic. Output values are typed for psycopg binding (dates become `date`).
"""

from datetime import date
from typing import Any

from app.domain.models import RESERVED_PARAMS, ParamSpec, QuerySpec, value_matches_type

MAX_STR_LEN = 200


class ParamError(ValueError):
    def __init__(self, param: str, message: str) -> None:
        super().__init__(f"{param}: {message}")
        self.param = param
        self.message = message


def _check_one(name: str, spec: ParamSpec, value: Any) -> int | float | str | bool | date:
    if not value_matches_type(value, spec.type):
        raise ParamError(name, f"expected {spec.type}")
    if spec.type == "str" and len(value) > MAX_STR_LEN:
        raise ParamError(name, f"must be at most {MAX_STR_LEN} characters")
    if spec.min is not None and value < spec.min:
        raise ParamError(name, f"must be >= {spec.min:g}")
    if spec.max is not None and value > spec.max:
        raise ParamError(name, f"must be <= {spec.max:g}")
    if spec.enum is not None and value not in spec.enum:
        raise ParamError(name, f"must be one of {spec.enum}")
    if spec.type == "float":
        return float(value)
    return date.fromisoformat(value) if spec.type == "date" else value


def validate_params(
    query: QuerySpec, supplied: dict[str, Any]
) -> dict[str, int | float | str | bool | date | None]:
    """Return a value for every declared param (supplied, else default, else None)."""
    for name in supplied:
        if name in RESERVED_PARAMS:
            raise ParamError(name, "reserved: injected by the server")
        if name not in query.params:
            raise ParamError(name, "unknown parameter")
    out: dict[str, int | float | str | bool | date | None] = {}
    for name, spec in query.params.items():
        if name in supplied:
            out[name] = _check_one(name, spec, supplied[name])
        elif spec.default is not None:
            out[name] = _check_one(name, spec, spec.default)
        elif spec.required:
            raise ParamError(name, "required")
        else:
            out[name] = None
    return out
