"""Textile Daemon RPC Request Router.

Dispatches incoming NDJSON requests to internal engine capabilities and formats
standardized responses.
"""

from __future__ import annotations

import contextlib
import inspect
import operator
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import orjson
import structlog

from textile.core.loom import Loom
from textile.core.loom.authorize import (
    TOTP,
    Authorizer,
)
from textile.core.loom.cord import (
    AsyncioScheduler,
    MemoryStreamBus,
    Scheduler,
    StreamBus,
    StreamFilter,
)
from textile.core.loom.protocol import LoomEngine
from textile.core.settings import File, Settings
from textile.core.skein import (
    Catalog,
    Compiler,
    Memory,
    Skein,
    discover_yarns,
)
from textile.core.skein.compiler import Default as DefaultCompiler
from textile.core.skein.package import DefaultPackageManager, PackageManager
from textile.core.skein.protocol import SkeinMesh
from textile.daemon.protocol import Router
from textile.daemon.requests import (
    CordsRecentRequest,
    SecurityCheckPolicyRequest,
    SecurityVerifyTotpRequest,
    StrandCallRequest,
    StrandsListRequest,
    TargetNameRequest,
    YarnInstallRequest,
    YarnSettingsSetRequest,
    YarnsListRequest,
    YarnUninstallRequest,
    YarnUpdateRequest,
)

DEFAULT_LAYER: int = 50
TOTP_CODE_LENGTH: int = 6

logger = structlog.get_logger(__name__)


def _to_strand_dict(
    strand: dict[str, Any], catalog: Catalog | None = None
) -> dict[str, Any]:
    yarn_name = strand.get("yarn_name", "")
    if not yarn_name and catalog is not None:
        provider_yarn = catalog.get_yarn_for_strand(strand.get("name", ""))
        yarn_name = provider_yarn.get("name", "") if provider_yarn else ""

    return {
        "name": strand.get("name", ""),
        "read": list(strand.get("read") or ()),
        "write": list(strand.get("write") or ()),
        "net": bool(strand.get("net", False)),
        "confirm": bool(strand.get("confirm", False)),
        "description": (strand.get("description") or "").strip(),
        "parameters": dict(strand.get("parameters") or {}),
        "required_parameters": list(
            strand.get("required") or strand.get("required_parameters") or []
        ),
        "yarn_name": yarn_name,
        "capability": strand.get("capability"),
        "timeout": strand.get("timeout"),
    }


def _to_yarn_dict(yarn: dict[str, Any], *, enabled: bool) -> dict[str, Any]:
    available = bool(yarn.get("available", True))
    dependencies = list(yarn.get("dependencies") or [])
    raw_strands = yarn.get("strands") or []
    strands = [s["name"] if isinstance(s, dict) else str(s) for s in raw_strands]

    return {
        "name": yarn.get("name", ""),
        "layer": yarn.get("layer", DEFAULT_LAYER),
        "version": yarn.get("version", "1.0.0"),
        "tailor": yarn.get("tailor", "unknown"),
        "description": (yarn.get("description") or "").strip(),
        "enabled": enabled,
        "available": available,
        "dependencies": dependencies,
        "strands_count": len(strands),
        "strands": strands,
        "source_file": yarn.get("location"),
    }


def _parse_output_data(raw_output: Any) -> Any | None:
    if isinstance(raw_output, (dict, list)):
        return raw_output
    if isinstance(raw_output, str):
        stripped = raw_output.strip()
        if (stripped.startswith("{") and stripped.endswith("}")) or (
            stripped.startswith("[") and stripped.endswith("]")
        ):
            with contextlib.suppress(Exception):
                return orjson.loads(stripped)
    return None


@dataclass(frozen=True, slots=True)
class RouterServices:
    """Optional auxiliary services injected into RequestRouter."""

    authorizer: Authorizer | None = None
    settings_store: Settings | None = None
    compiler: Compiler | None = None
    daemon_status_provider: Callable[[], dict[str, Any]] | None = None
    package_manager: PackageManager | None = None
    stream_bus: StreamBus | None = None
    cord_scheduler: Scheduler | None = None


class RequestRouter(Router):
    """Dispatches incoming NDJSON protocol actions to Textile subsystem handlers."""

    def __init__(
        self,
        catalog: Catalog | None = None,
        skein: SkeinMesh | None = None,
        loom: LoomEngine | None = None,
        services: RouterServices | None = None,
    ) -> None:
        svc = services or RouterServices()
        self.catalog = catalog if catalog is not None else Memory.empty()
        self.settings_store: Settings = svc.settings_store or (
            getattr(skein, "settings_store", File()) if skein is not None else File()
        )
        self.skein = (
            skein
            if skein is not None
            else Skein(settings_store=self.settings_store, catalog=self.catalog)
        )
        self._sync_skein_catalog()
        self.loom = loom if loom is not None else Loom()
        self.authorizer = svc.authorizer if svc.authorizer is not None else TOTP()
        self.compiler: Compiler = svc.compiler or DefaultCompiler(
            settings_store=self.settings_store
        )
        self._daemon_status_provider = svc.daemon_status_provider
        self.package_manager: PackageManager = (
            svc.package_manager or DefaultPackageManager(settings=self.settings_store)
        )
        self.stream_bus: StreamBus = svc.stream_bus or MemoryStreamBus()
        self.cord_scheduler: Scheduler = svc.cord_scheduler or AsyncioScheduler(
            catalog_provider=lambda: self.catalog,
            stream_bus=self.stream_bus,
        )

        self._handlers = {
            "ping": self._handle_ping,
            "daemon.status": self._handle_daemon_status,
            "system.status": self._handle_system_status,
            "cords.list": self._handle_cords_list,
            "cords.recent": self._handle_cords_recent,
            "cords.trigger": self._handle_cords_trigger,
            "strands.list": self._handle_strands_list,
            "strands.get": self._handle_strands_get,
            "strands.count": self._handle_strands_count,
            "strands.call": self._handle_strands_call,
            "yarns.list": self._handle_yarns_list,
            "yarns.get": self._handle_yarns_get,
            "yarns.count": self._handle_yarns_count,
            "yarns.enable": self._handle_yarns_enable,
            "yarns.disable": self._handle_yarns_disable,
            "yarns.toggle": self._handle_yarns_toggle,
            "yarns.install": self._handle_yarns_install,
            "yarns.uninstall": self._handle_yarns_uninstall,
            "yarns.update": self._handle_yarns_update,
            "yarns.list_installed": self._handle_yarns_list_installed,
            "yarns.settings.get": self._handle_yarns_settings_get,
            "yarns.settings.set": self._handle_yarns_settings_set,
            "yarns.settings.all": self._handle_yarns_settings_all,
            "yarns.tree": self._handle_yarns_tree,
            "yarns.paths": self._handle_yarns_paths,
            "yarns.reload": self._handle_yarns_reload,
            "skein.settings.get": self._handle_skein_settings_get,
            "skein.settings.set": self._handle_skein_settings_set,
            "loom.settings.get": self._handle_loom_settings_get,
            "loom.settings.set": self._handle_loom_settings_set,
            "security.totp_secret": self._handle_security_totp_secret,
            "security.totp_code": self._handle_security_totp_code,
            "security.totp.secret": self._handle_security_totp_secret,
            "security.totp.code": self._handle_security_totp_code,
            "security.verify_totp": self._handle_security_verify_totp,
            "security.check_policy": self._handle_security_check_policy,
        }

        self._parsers: dict[str, Callable[[dict[str, Any]], Any]] = {
            "cords.recent": CordsRecentRequest.from_params,
            "cords.trigger": lambda p: TargetNameRequest.from_params(p, "name"),
            "strands.list": StrandsListRequest.from_params,
            "strands.get": lambda p: TargetNameRequest.from_params(p, "name"),
            "strands.call": StrandCallRequest.from_params,
            "yarns.list": YarnsListRequest.from_params,
            "yarns.get": lambda p: TargetNameRequest.from_params(p, "name"),
            "yarns.enable": lambda p: TargetNameRequest.from_params(p, "name"),
            "yarns.disable": lambda p: TargetNameRequest.from_params(p, "name"),
            "yarns.toggle": lambda p: TargetNameRequest.from_params(p, "name"),
            "yarns.install": YarnInstallRequest.from_params,
            "yarns.uninstall": YarnUninstallRequest.from_params,
            "yarns.update": YarnUpdateRequest.from_params,
            "yarns.settings.get": lambda p: TargetNameRequest.from_params(p, "name"),
            "yarns.settings.set": YarnSettingsSetRequest.from_params,
            "skein.settings.set": lambda p: p,
            "loom.settings.set": lambda p: p,
            "security.verify_totp": SecurityVerifyTotpRequest.from_params,
            "security.check_policy": SecurityCheckPolicyRequest.from_params,
        }

    def _sync_skein_catalog(self) -> None:
        setter = getattr(self.skein, "set_catalog", None)
        if callable(setter):
            setter(self.catalog)

    def set_status_provider(self, provider: Callable[[], dict[str, Any]]) -> None:
        """Register a callback provider for daemon runtime status."""
        self._daemon_status_provider = provider

    async def dispatch(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Dispatch incoming parsed RPC request dictionary to appropriate handler."""
        req_id = payload.get("id")
        action = payload.get("action")
        params = dict(payload.get("params") or {})
        for k, v in payload.items():
            if k not in ("id", "action", "params"):
                params.setdefault(k, v)

        req_id_str = str(req_id) if req_id is not None else ""
        action_str = str(action) if action is not None else ""

        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=req_id_str,
            action=action_str,
        )

        if not action or not isinstance(action, str):
            logger.warning(
                "textile.daemon.rpc.invalid", error="Missing or invalid 'action'"
            )
            return {
                "id": req_id,
                "success": False,
                "error": "Missing or invalid 'action' parameter in request",
            }

        handler = self._handlers.get(action)
        if not handler:
            logger.warning("textile.daemon.rpc.unknown", action=action_str)
            return {
                "id": req_id,
                "success": False,
                "error": f"Unknown action: '{action}'.",
            }

        parser = self._parsers.get(action)
        start_time = time.perf_counter()
        logger.debug("textile.daemon.rpc.received", action=action_str)
        try:
            req_arg = parser(params) if parser is not None else None
            if inspect.iscoroutinefunction(handler):
                result = await (handler(req_arg) if req_arg is not None else handler())
            else:
                result = handler(req_arg) if req_arg is not None else handler()

            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            logger.info(
                "textile.daemon.rpc.completed",
                action=action_str,
                duration_ms=round(elapsed_ms, 3),
            )
            response: dict[str, Any] = {
                "id": req_id,
                "success": True,
                "data": result,
            }
        except (
            AttributeError,
            ImportError,
            KeyError,
            LookupError,
            NameError,
            OSError,
            RuntimeError,
            TimeoutError,
            TypeError,
            ValueError,
        ) as err:
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            logger.error(
                "textile.daemon.rpc.failed",
                action=action_str,
                error=str(err),
                duration_ms=round(elapsed_ms, 3),
                exc_info=True,
            )
            response = {
                "id": req_id,
                "success": False,
                "error": str(err),
            }

        return response

    def _handle_ping(self) -> str:
        return "pong"

    def _handle_daemon_status(self) -> dict[str, Any]:
        if self._daemon_status_provider:
            return self._daemon_status_provider()
        return {"running": True}

    def _handle_system_status(self) -> dict[str, Any]:
        strands = self.catalog.get_all_strands()
        all_yarns = self.catalog.get_all_yarns()
        active_yarns = self.catalog.get_active_yarns()
        total_y = len(all_yarns)
        active_y = len(active_yarns)
        disabled_y = max(0, total_y - active_y)

        confirmed = sum(1 for s in strands if s.get("confirm", False))
        net = sum(1 for s in strands if s.get("net", False))
        mutating = sum(1 for s in strands if s.get("write"))
        read_only = len(strands) - mutating

        return {
            "bootstrapped": True,
            "yarns": {"total": total_y, "active": active_y, "disabled": disabled_y},
            "strands": {
                "total": len(strands),
                "confirmed": confirmed,
                "read_only": read_only,
                "mutating": mutating,
                "net": net,
            },
        }

    def _handle_strands_list(self, req: StrandsListRequest) -> list[dict[str, Any]]:
        all_strands = self.catalog.get_all_strands()
        filtered = []

        for s in all_strands:
            info = _to_strand_dict(s, self.catalog)
            if req.yarn and info["yarn_name"].lower() != req.yarn:
                continue
            if req.query:
                match_name = req.query in info["name"].lower()
                match_desc = req.query in info["description"].lower()
                match_cap = req.query in (info["capability"] or "").lower()
                if not (match_name or match_desc or match_cap):
                    continue
            filtered.append(info)

        filtered.sort(key=operator.itemgetter("name"))
        return filtered

    def _handle_strands_get(self, req: TargetNameRequest) -> dict[str, Any] | None:
        target = self.catalog.get_strand(req.name)
        return _to_strand_dict(target, self.catalog) if target else None

    def _handle_strands_count(self) -> dict[str, int]:
        strands = self.catalog.get_all_strands()
        confirmed = sum(1 for s in strands if s.get("confirm", False))
        net = sum(1 for s in strands if s.get("net", False))
        mutating = sum(1 for s in strands if s.get("write"))
        read_only = len(strands) - mutating
        return {
            "total": len(strands),
            "confirmed": confirmed,
            "read_only": read_only,
            "mutating": mutating,
            "net": net,
        }

    def _resolve_call_target(
        self,
        yarn_param: str | None,
        strand_param: str,
    ) -> tuple[dict[str, Any] | None, str | None]:
        target_dict: dict[str, Any] | None = None
        if yarn_param:
            target_yarn = self.catalog.get_yarn(yarn_param)
            if not target_yarn:
                return None, f"Yarn '{yarn_param}' not found or not enabled."
            strands = target_yarn.get("strands", [])
            target_strand = next(
                (
                    s
                    for s in strands
                    if isinstance(s, dict) and s.get("name") == strand_param
                ),
                None,
            )
            if not target_strand:
                return (
                    None,
                    f"Strand '{strand_param}' not found on yarn '{yarn_param}'.",
                )
            target_dict = dict(target_strand)
            target_dict.setdefault("yarn_name", target_yarn.get("name", yarn_param))
            target_dict.setdefault("location", target_yarn.get("location", ""))
        else:
            target = self.catalog.resolve(strand_param)
            if not target:
                return (
                    None,
                    f"Strand '{strand_param}' not found or no provider yarn is "
                    "enabled.",
                )
            target_dict = dict(target)

        yarn_name = target_dict.get("yarn_name", "")
        if yarn_name and "yarn_settings" not in target_dict:
            all_settings = self.settings_store.load_settings()
            target_dict["yarn_settings"] = all_settings.get(yarn_name, {})

        return target_dict, None

    async def _handle_strands_call(self, req: StrandCallRequest) -> dict[str, Any]:
        target_resolved, err_msg = self._resolve_call_target(req.yarn, req.strand)
        if not target_resolved or err_msg:
            return {
                "strand_name": req.strand,
                "yarn_name": req.yarn or "unknown",
                "success": False,
                "output": f"Error: {err_msg}",
                "data": None,
                "error": err_msg,
                "caller": req.caller,
            }

        args = dict(req.args)
        otp = req.otp

        params_dict = target_resolved.get("parameters") or {}
        if req.positional_args and params_dict:
            param_names = [k for k in params_dict if k != "otp"]
            has_trailing_otp = (
                len(req.positional_args) == len(param_names) + 1
                and str(req.positional_args[-1]).isdigit()
                and len(str(req.positional_args[-1])) == TOTP_CODE_LENGTH
            )
            positional = list(req.positional_args)
            if has_trailing_otp and not otp:
                otp = str(positional.pop())
            for p_name, val in zip(param_names, positional, strict=False):
                if p_name not in args:
                    args[p_name] = val

        raw_res = await self.loom.execute(target_resolved, args=args, otp=otp)

        raw_str = str(raw_res)
        success = not raw_str.startswith("Error:")
        error_msg = raw_str[6:].strip() if not success else None
        parsed_data = _parse_output_data(raw_res) if success else None

        return {
            "strand_name": req.strand,
            "yarn_name": target_resolved.get("yarn_name", req.yarn or "unknown"),
            "success": success,
            "output": raw_str,
            "data": parsed_data,
            "error": error_msg,
            "caller": req.caller,
        }

    def _handle_yarns_list(self, req: YarnsListRequest) -> list[dict[str, Any]]:
        target_yarns = (
            self.catalog.get_active_yarns()
            if req.active_only
            else self.catalog.get_all_yarns()
        )
        result = [
            _to_yarn_dict(yarn, enabled=self.skein.is_enabled(name))
            for name, yarn in target_yarns.items()
        ]
        result.sort(key=lambda y: (-y["layer"], y["name"]))
        return result

    def _handle_yarns_get(self, req: TargetNameRequest) -> dict[str, Any] | None:
        yarn = self.catalog.get_yarn(req.name)
        if yarn is None:
            return None
        return _to_yarn_dict(yarn, enabled=self.skein.is_enabled(req.name))

    def _handle_yarns_count(self) -> dict[str, int]:
        all_y = self.catalog.get_all_yarns()
        active_y = self.catalog.get_active_yarns()
        total = len(all_y)
        active = len(active_y)
        return {"total": total, "active": active, "disabled": max(0, total - active)}

    def _handle_yarns_enable(self, req: TargetNameRequest) -> dict[str, bool]:
        self.skein.enable_yarn(req.name)
        all_y = self.catalog.get_all_yarns()
        self.catalog = self.compiler.compile(all_y.values(), all_yarns=all_y)
        self._sync_skein_catalog()
        return {"enabled": self.skein.is_enabled(req.name)}

    def _handle_yarns_disable(self, req: TargetNameRequest) -> dict[str, bool]:
        self.skein.disable_yarn(req.name)
        all_y = self.catalog.get_all_yarns()
        self.catalog = self.compiler.compile(all_y.values(), all_yarns=all_y)
        self._sync_skein_catalog()
        return {"enabled": self.skein.is_enabled(req.name)}

    def _handle_yarns_toggle(self, req: TargetNameRequest) -> dict[str, bool]:
        if self.skein.is_enabled(req.name):
            return self._handle_yarns_disable(req)
        return self._handle_yarns_enable(req)

    def _handle_yarns_settings_get(self, req: TargetNameRequest) -> dict[str, Any]:
        data = self.settings_store.load_settings().get(req.name, {})
        return dict(data) if isinstance(data, dict) else {}

    def _handle_yarns_settings_set(
        self, req: YarnSettingsSetRequest
    ) -> dict[str, bool]:
        all_settings = self.settings_store.load_settings()
        all_settings[req.name] = req.settings
        self.settings_store.save_settings(all_settings)
        return {"success": True}

    def _handle_yarns_settings_all(self) -> dict[str, Any]:
        return self.settings_store.load_settings()

    def _handle_yarns_tree(self) -> dict[str, list[dict[str, Any]]]:
        return self.catalog.get_yarn_tree(is_enabled=self.skein.is_enabled)

    def _handle_yarns_paths(self) -> list[str]:
        return [str(p) for p in self.skein.get_search_paths()]

    async def _handle_yarns_install(self, req: YarnInstallRequest) -> dict[str, Any]:
        result = await self.package_manager.install(
            repo_url=req.repo_url,
            name=req.name,
            ref=req.ref,
        )
        if result.success:
            self.reload()
        return {
            "success": result.success,
            "yarn_name": result.yarn_name,
            "install_path": str(result.install_path) if result.install_path else None,
            "commit_sha": result.commit_sha,
            "strands": result.strands,
            "error": result.error,
        }

    async def _handle_yarns_uninstall(
        self, req: YarnUninstallRequest
    ) -> dict[str, Any]:
        result = await self.package_manager.uninstall(yarn_name=req.yarn_name)
        if result.success:
            self.reload()
        return {
            "success": result.success,
            "yarn_name": result.yarn_name,
            "error": result.error,
        }

    async def _handle_yarns_update(self, req: YarnUpdateRequest) -> dict[str, Any]:
        results = await self.package_manager.update(
            yarn_name=req.yarn_name, ref=req.ref
        )
        if any(r.updated for r in results):
            self.reload()
        return {
            "results": [
                {
                    "success": r.success,
                    "yarn_name": r.yarn_name,
                    "previous_commit": r.previous_commit,
                    "new_commit": r.new_commit,
                    "updated": r.updated,
                    "strands": r.strands,
                    "error": r.error,
                }
                for r in results
            ]
        }

    async def _handle_yarns_list_installed(self) -> list[dict[str, Any]]:
        packages = await self.package_manager.list_installed()
        return [
            {
                "yarn_name": p.yarn_name,
                "path": str(p.path),
                "commit_sha": p.commit_sha,
                "branch": p.branch,
                "strands": p.strands,
                "is_enabled": p.is_enabled,
            }
            for p in packages
        ]

    def reload(self) -> dict[str, Any]:
        """Reload all yarns and rebuild symbol catalog."""
        discovered = discover_yarns(search_paths=self.skein.get_search_paths())
        new_catalog = self.compiler.compile(discovered.values(), all_yarns=discovered)
        self.catalog = new_catalog
        self._sync_skein_catalog()
        self.cord_scheduler.reload()

        return {
            "success": True,
            "yarns": len(discovered),
            "cords": len(new_catalog.get_all_cords()),
        }

    def _handle_cords_list(self) -> list[dict[str, Any]]:
        return self.cord_scheduler.list_cords()

    def _handle_cords_recent(self, req: CordsRecentRequest) -> list[dict[str, Any]]:
        stream_filter = StreamFilter(
            topics=req.topics,
            yarns=req.yarns,
            min_level=req.min_level,
        )
        return [
            s.to_dict()
            for s in self.stream_bus.recent(
                limit=req.limit, stream_filter=stream_filter
            )
        ]

    async def _handle_cords_trigger(
        self, req: TargetNameRequest
    ) -> list[dict[str, Any]]:
        emitted = await self.cord_scheduler.trigger(req.name)
        return [s.to_dict() for s in emitted]

    def _handle_yarns_reload(self) -> dict[str, Any]:
        return self.reload()

    def _handle_skein_settings_get(self) -> dict[str, Any]:
        return self.settings_store.load_skein_config()

    def _handle_skein_settings_set(
        self, req: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        params = req or {}
        config = params.get("config", params)
        current = self.settings_store.load_skein_config()
        current.update(config)
        self.settings_store.save_skein_config(current)
        self.reload()
        return {"success": True, "config": self.settings_store.load_skein_config()}

    def _handle_loom_settings_get(self) -> dict[str, Any]:
        return self.settings_store.load_loom_config()

    def _handle_loom_settings_set(
        self, req: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        params = req or {}
        config = params.get("config", params)
        current = self.settings_store.load_loom_config()
        for k, v in config.items():
            if isinstance(v, dict) and isinstance(current.get(k), dict):
                current[k].update(v)
            else:
                current[k] = v
        self.settings_store.save_loom_config(current)
        return {"success": True, "config": self.settings_store.load_loom_config()}

    def _handle_security_totp_secret(self) -> dict[str, str]:
        sec = getattr(self.authorizer, "secret", "")
        return {"secret": str(sec)}

    def _handle_security_totp_code(self) -> dict[str, str]:
        get_code = getattr(self.authorizer, "get_current_code", None)
        code = get_code() if callable(get_code) else ""
        return {"code": str(code)}

    def _handle_security_verify_totp(
        self, req: SecurityVerifyTotpRequest
    ) -> dict[str, bool]:
        verify_fn = getattr(self.authorizer, "verify_and_consume", None)
        if callable(verify_fn):
            return {"valid": bool(verify_fn(req.code))}
        return {"valid": False}

    def _handle_security_check_policy(
        self, req: SecurityCheckPolicyRequest
    ) -> dict[str, Any]:
        strand = self.catalog.get_strand(req.strand_name)
        if strand is None:
            return {
                "allowed": False,
                "reason": f"Strand '{req.strand_name}' not found.",
            }

        if hasattr(self.authorizer, "authorize"):
            allowed, reason = self.authorizer.authorize(strand, otp=req.otp)
            return {"allowed": allowed, "reason": reason}

        return {"allowed": True, "reason": None}


__all__ = ["RequestRouter", "Router"]
