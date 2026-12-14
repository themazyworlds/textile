"""Standard Schema Validator and Type Coercion Strategy."""

from __future__ import annotations

from typing import Any

from textile.core.loom.validate.protocol import Validator


def _check_empty_required_args(
    strand_name: str,
    clean_args: dict[str, Any],
    parameters: dict[str, Any] | None,
    required: list[str] | None,
) -> str | None:
    """Check for required string parameters that are empty or whitespace only."""
    if not required:
        return None
    for r in required:
        if (
            r in clean_args
            and isinstance(clean_args[r], str)
            and not clean_args[r].strip()
        ):
            p_type = (parameters or {}).get(r, {}).get("type", "value")
            return (
                f"Validation Hint: Strand '{strand_name}' expected required "
                f"parameter '{r}' (type: {p_type}), but it went missing in action!"
            )
    return None


def _coerce_value(v: Any, p_type: str) -> Any:
    """Coerce value to target schema type."""
    if p_type == "integer" and not isinstance(v, bool):
        return int(v)
    if p_type == "number" and not isinstance(v, bool):
        return float(v)
    if p_type == "boolean":
        return (
            v.lower() in {"true", "1", "yes", "on"} if isinstance(v, str) else bool(v)
        )
    if p_type == "string":
        return str(v)
    return v


def _validate_pure_python(
    strand_name: str,
    clean_args: dict[str, Any],
    parameters: dict[str, Any] | None,
    required: list[str] | None,
) -> tuple[str | None, dict[str, Any]]:
    """Validate and coerce arguments without Pydantic."""
    params = parameters or {}
    req = required or []

    for r in req:
        if r not in clean_args:
            p_type = params.get(r, {}).get("type", "value")
            return (
                f"Validation Hint: Strand '{strand_name}' expected required "
                f"parameter '{r}' (type: {p_type}), but it went missing in action!",
                clean_args,
            )

    coerced: dict[str, Any] = {}
    for k, v in clean_args.items():
        if k not in params:
            coerced[k] = v
            continue

        p_info = params[k]
        if isinstance(p_info, dict) and "enum" in p_info:
            allowed = p_info["enum"]
            if v not in allowed:
                return (
                    f"Validation Hint: Strand '{strand_name}' parameter '{k}' failed: "
                    f"value '{v}' not allowed. Available options: {allowed}",
                    clean_args,
                )

        p_type = p_info.get("type") if isinstance(p_info, dict) else None

        if not p_type or v is None:
            coerced[k] = v
            continue

        try:
            coerced[k] = _coerce_value(v, p_type)
        except ValueError, TypeError, OverflowError:
            return (
                f"Validation Hint: Strand '{strand_name}' parameter '{k}' validation "
                f"failed: unable to coerce '{v}' to {p_type}",
                clean_args,
            )

    return None, coerced


def validate_strand_arguments(
    strand_name: str,
    args: dict[str, Any],
    parameters: dict[str, Any] | None = None,
    required: list[str] | None = None,
) -> tuple[str | None, dict[str, Any]]:
    """Strictly validates arguments using fast pure-Python type coercion and boundary
    checks."""
    clean_args = args.copy()
    if empty_err := _check_empty_required_args(
        strand_name, clean_args, parameters, required
    ):
        return empty_err, args

    real_params = {k: v for k, v in (parameters or {}).items() if k != "otp"}
    if not real_params:
        return None, clean_args

    return _validate_pure_python(strand_name, clean_args, parameters, required)


class Schema(Validator):
    """Standard schema validation and type coercion strategy."""

    def validate(
        self,
        strand: dict[str, Any],
        args: dict[str, Any],
    ) -> tuple[str | None, dict[str, Any]]:
        return validate_strand_arguments(
            strand_name=str(strand.get("name", "")),
            args=args,
            parameters=strand.get("parameters"),
            required=strand.get("required"),
        )


__all__ = [
    "Schema",
    "validate_strand_arguments",
]
