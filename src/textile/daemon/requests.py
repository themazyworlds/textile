"""Textile Daemon RPC Request Models.

Implements 'Parse, Don't Validate' boundary DTOs for incoming Unix domain socket
actions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Self

__all__ = [
    "CordsRecentRequest",
    "SecurityCheckPolicyRequest",
    "SecurityVerifyTotpRequest",
    "StrandCallRequest",
    "StrandsListRequest",
    "StreamSubscribeRequest",
    "TargetNameRequest",
    "YarnInstallRequest",
    "YarnSettingsSetRequest",
    "YarnUninstallRequest",
    "YarnUpdateRequest",
    "YarnsListRequest",
]


@dataclass(frozen=True, slots=True)
class TargetNameRequest:
    """Canonical request for operations identifying a single target name."""

    name: str

    @classmethod
    def from_params(cls, params: dict[str, Any], default_field: str = "name") -> Self:
        target = (
            params.get(default_field)
            or params.get("name")
            or params.get("yarn")
            or params.get("strand")
            or ""
        )
        name = str(target).strip()
        if not name:
            raise ValueError(f"Missing required parameter '{default_field}'")
        return cls(name=name)


@dataclass(frozen=True, slots=True)
class StrandCallRequest:
    """Canonical request payload for calling an executable strand."""

    strand: str
    yarn: str | None = None
    args: dict[str, Any] = field(default_factory=dict)
    otp: str | None = None
    caller: str = "unix_socket"
    positional_args: list[Any] | None = None

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Self:
        yarn_param = str(params.get("yarn") or "").strip()
        strand_param = str(params.get("strand") or params.get("name") or "").strip()

        for delim in (":", " "):
            if not strand_param and delim in yarn_param:
                yarn_param, strand_param = yarn_param.split(delim, 1)
                break
            if strand_param and delim in strand_param and not yarn_param:
                yarn_param, strand_param = strand_param.split(delim, 1)
                break

        yarn_name = yarn_param.strip() or None
        strand_name = strand_param.strip()
        if not strand_name:
            raise ValueError(
                "Missing required parameter 'name' or 'strand' for strands.call"
            )

        raw_args = params.get("args")
        args = dict(raw_args) if isinstance(raw_args, dict) else {}
        raw_otp = (
            params.get("otp")
            if params.get("otp") is not None
            else args.pop("otp", None)
        )
        otp = (
            str(raw_otp).replace(" ", "").replace("-", "").strip()
            if raw_otp is not None
            else None
        )
        caller = str(params.get("caller") or "unix_socket")
        positional = params.get("positional_args")
        pos_list = list(positional) if isinstance(positional, list) else None

        return cls(
            strand=strand_name,
            yarn=yarn_name,
            args=args,
            otp=otp,
            caller=caller,
            positional_args=pos_list,
        )


@dataclass(frozen=True, slots=True)
class StrandsListRequest:
    """Filtering criteria for querying registered strands."""

    tier: str | None = None
    yarn: str | None = None
    query: str | None = None

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Self:
        norm_tier = str(params["tier"]).strip().lower() if params.get("tier") else None
        norm_yarn = str(params["yarn"]).strip().lower() if params.get("yarn") else None
        norm_query = (
            str(params["query"]).strip().lower() if params.get("query") else None
        )
        return cls(tier=norm_tier, yarn=norm_yarn, query=norm_query)


@dataclass(frozen=True, slots=True)
class YarnsListRequest:
    """Filtering criteria for querying registered yarns."""

    active_only: bool = False

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Self:
        return cls(active_only=bool(params.get("active_only", False)))


@dataclass(frozen=True, slots=True)
class YarnSettingsSetRequest:
    """Configuration update payload for a specific yarn."""

    name: str
    settings: dict[str, Any]

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Self:
        name = str(params.get("name") or "").strip()
        if not name:
            raise ValueError("Missing required parameter 'name' for yarns.settings.set")
        settings = params.get("settings")
        if not isinstance(settings, dict):
            raise ValueError("Parameter 'settings' must be a dictionary")
        return cls(name=name, settings=settings)


@dataclass(frozen=True, slots=True)
class SecurityVerifyTotpRequest:
    """TOTP verification payload."""

    code: str

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Self:
        code = str(params.get("code") or params.get("otp") or "").strip()
        if not code:
            raise ValueError(
                "Missing required parameter 'code' for security.verify_totp"
            )
        return cls(code=code)


@dataclass(frozen=True, slots=True)
class SecurityCheckPolicyRequest:
    """Policy authorization inquiry payload."""

    strand_name: str
    otp: str | None = None

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Self:
        name = str(
            params.get("strand_name")
            or params.get("name")
            or params.get("strand")
            or ""
        ).strip()
        if not name:
            raise ValueError("Missing required parameter 'strand_name'")
        otp = str(params["otp"]) if params.get("otp") is not None else None
        return cls(strand_name=name, otp=otp)


@dataclass(frozen=True, slots=True)
class YarnInstallRequest:
    """Request payload for installing a Yarn package from a Git repository."""

    repo_url: str
    name: str | None = None
    ref: str | None = None

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Self:
        url = str(params.get("repo_url") or params.get("url") or "").strip()
        if not url:
            raise ValueError(
                "Missing required parameter 'repo_url' or 'url' for yarns.install"
            )
        name = str(params["name"]).strip() if params.get("name") else None
        ref = str(params["ref"]).strip() if params.get("ref") else None
        return cls(repo_url=url, name=name, ref=ref)


@dataclass(frozen=True, slots=True)
class YarnUninstallRequest:
    """Request payload for uninstalling a Yarn package."""

    yarn_name: str

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Self:
        raw = str(
            params.get("name") or params.get("yarn") or params.get("yarn_name") or ""
        ).strip()
        if not raw:
            raise ValueError("Missing required parameter 'name' for yarns.uninstall")
        return cls(yarn_name=raw)


@dataclass(frozen=True, slots=True)
class YarnUpdateRequest:
    """Request payload for updating installed Yarn packages."""

    yarn_name: str | None = None
    ref: str | None = None

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Self:
        raw_name = params.get("name") or params.get("yarn") or params.get("yarn_name")
        yarn_name = str(raw_name).strip() if raw_name else None
        ref = str(params["ref"]).strip() if params.get("ref") else None
        return cls(yarn_name=yarn_name, ref=ref)


def _to_str_tuple(raw: Any) -> tuple[str, ...]:
    if isinstance(raw, (list, tuple, set)):
        return tuple(str(x).strip() for x in raw if str(x).strip())
    if isinstance(raw, str) and raw.strip():
        return (raw.strip(),)
    return ()


@dataclass(frozen=True, slots=True)
class CordsRecentRequest:
    """Query criteria for reading buffered cord stream signals."""

    limit: int = 50
    topics: tuple[str, ...] = ()
    yarns: tuple[str, ...] = ()
    min_level: str | None = None

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Self:
        limit = max(0, int(params.get("limit", 50)))
        topics = _to_str_tuple(params.get("topics") or params.get("topic"))
        yarns = _to_str_tuple(params.get("yarns") or params.get("yarn"))
        min_level = (
            str(params["min_level"]).strip().lower()
            if params.get("min_level")
            else None
        )
        return cls(limit=limit, topics=topics, yarns=yarns, min_level=min_level)


@dataclass(frozen=True, slots=True)
class StreamSubscribeRequest:
    """Subscription parameters for streaming live cord signals over Unix socket."""

    topics: tuple[str, ...] = ()
    yarns: tuple[str, ...] = ()
    min_level: str | None = None
    replay: int = 0

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> Self:
        topics = _to_str_tuple(params.get("topics") or params.get("topic"))
        yarns = _to_str_tuple(params.get("yarns") or params.get("yarn"))
        min_level = (
            str(params["min_level"]).strip().lower()
            if params.get("min_level")
            else None
        )
        replay = max(0, int(params.get("replay", 0)))
        return cls(topics=topics, yarns=yarns, min_level=min_level, replay=replay)
