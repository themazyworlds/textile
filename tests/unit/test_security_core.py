"""
Textile Core Layer 1 - Security & 2FA TOTP Engine Unit Tests.
Verifies RFC 6238 TOTP verification, single-use replay prevention, and policy enforcement.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

import pyotp
import pytest
from hypothesis import given
from hypothesis import strategies as st

from textile.core.loom import Loom, create_pipeline
from textile.core.loom.authorize import TOTP, Null
from textile.core.skein.compiler import Default as SkeinCompiler


@pytest.fixture
def totp_manager() -> tuple[str, TOTP]:
    secret = pyotp.random_base32()
    return secret, TOTP(secret=secret, notifier=Null())


@pytest.fixture
def elevated_yarn() -> dict[str, Any]:
    async def _dummy_install(packages: str = "", **kwargs: Any) -> str:
        _ = kwargs
        return f"Error: Package '{packages}' failed to install."

    return {
        "name": "mock_elevated",
        "layer": 10,
        "description": "Mock Yarn",
        "strands": [
            {
                "name": "mock_privileged_install",
                "description": "Mock install",
                "confirm": True,
                "parameters": {
                    "packages": {"type": "string", "description": "Package name"}
                },
                "handler": _dummy_install,
                "yarn_name": "mock_elevated",
            }
        ],
    }


@pytest.fixture
def validated_yarn() -> dict[str, Any]:
    async def _dummy_fn(args: Any) -> str:
        _ = args
        return "Success"

    return {
        "name": "mock_val_yarn",
        "layer": 10,
        "description": "Mock Val Yarn",
        "strands": [
            {
                "name": "mock_strict_strand",
                "description": "Mock strict strand",
                "confirm": True,
                "parameters": {
                    "target": {"type": "string", "description": "Target path"}
                },
                "required": ["target"],
                "handler": _dummy_fn,
                "yarn_name": "mock_val_yarn",
            }
        ],
    }


def test_totp_verification_success_and_replay_rejection(
    totp_manager: tuple[str, TOTP],
) -> None:
    secret, mgr = totp_manager
    code = pyotp.TOTP(secret).now()

    assert mgr.verify_and_consume(code) is True
    assert mgr.verify_and_consume(code) is False


@pytest.mark.parametrize("bad_code", ["000000", "", "abc", "12345"])
def test_totp_invalid_code_fails(totp_manager: tuple[str, TOTP], bad_code: str) -> None:
    _, mgr = totp_manager
    assert mgr.verify_and_consume(bad_code) is False


@given(arbitrary_code=st.text())
def test_totp_arbitrary_text_never_crashes(arbitrary_code: str) -> None:
    secret = pyotp.random_base32()
    mgr = TOTP(secret=secret, notifier=Null())
    valid_now = pyotp.TOTP(secret).now()
    if arbitrary_code != valid_now:
        assert mgr.verify_and_consume(arbitrary_code) is False


def test_totp_secret_generation_and_uri() -> None:
    auth = TOTP()
    assert len(auth.secret) >= 16
    assert auth.uri.startswith("otpauth://totp/Textile")
    assert f"secret={auth.secret}" in auth.uri


def test_strand_without_confirm_allows_without_otp(
    totp_manager: tuple[str, TOTP],
) -> None:
    _, authorizer = totp_manager
    strand = {"name": "sensors_get_telemetry", "confirm": False}
    passed, err = authorizer.authorize(strand)
    assert passed is True
    assert err is None


def test_strand_with_confirm_requires_2fa(totp_manager: tuple[str, TOTP]) -> None:
    secret, authorizer = totp_manager
    strand = {"name": "file_op", "confirm": True}
    code = pyotp.TOTP(secret).now()

    passed, err = authorizer.authorize(strand)
    assert passed is False
    assert "2FA Confirmation Required" in str(err)

    passed_ok, err_ok = authorizer.authorize(strand, otp=code)
    assert passed_ok is True
    assert err_ok is None

    passed_replay, err_replay = authorizer.authorize(strand, otp=code)
    assert passed_replay is False
    assert "Invalid or expired 2FA code" in str(err_replay)


def test_otp_drift_and_monotonic_replay_protection(
    totp_manager: tuple[str, TOTP],
) -> None:
    secret, authorizer = totp_manager
    totp = pyotp.TOTP(secret)

    base_step = int(time.time() / 30)
    curr_time = datetime.fromtimestamp(base_step * 30, tz=UTC)
    curr_code = totp.at(curr_time)

    assert authorizer.verify_and_consume(curr_code) is True
    assert authorizer.verify_and_consume(curr_code) is False

    past_time = datetime.fromtimestamp((base_step - 1) * 30, tz=UTC)
    past_code = totp.at(past_time)
    assert authorizer.verify_and_consume(past_code) is False


@pytest.mark.asyncio
async def test_loom_unmasked_error_propagation(elevated_yarn: dict[str, Any]) -> None:
    catalog = SkeinCompiler().compile([elevated_yarn])
    auth = TOTP()
    loom = Loom(create_pipeline(authorizer=auth))
    code = pyotp.TOTP(auth.secret).now()

    target = catalog.resolve("mock_privileged_install")
    assert target is not None
    res = await loom.execute(target, args={"packages": "invalid_pkg_123"}, otp=code)
    assert "Package 'invalid_pkg_123' failed to install." in res


@pytest.mark.asyncio
async def test_loom_pre_otp_schema_validation(validated_yarn: dict[str, Any]) -> None:
    catalog = SkeinCompiler().compile([validated_yarn])
    loom = Loom()

    target = catalog.resolve("mock_strict_strand")
    assert target is not None
    res_missing = await loom.execute(target)
    assert "Error: Validation Hint" in res_missing
    assert "target" in res_missing


@pytest.mark.asyncio
async def test_loom_confirmation_challenge_notice_flow(
    elevated_yarn: dict[str, Any],
) -> None:
    catalog = SkeinCompiler().compile([elevated_yarn])
    auth = TOTP()
    loom = Loom(create_pipeline(authorizer=auth))

    target = catalog.resolve("mock_privileged_install")
    assert target is not None

    notice = await loom.execute(target, args={"packages": "test_pkg"})
    assert "Confirmation is required for 'mock_privileged_install'" in notice
    assert not notice.startswith("Error:")

    code = pyotp.TOTP(auth.secret).now()
    res_ok = await loom.execute(target, args={"packages": "test_pkg"}, otp=code)
    assert "Package 'test_pkg' failed to install." in res_ok

    res_bad = await loom.execute(target, args={"packages": "test_pkg"}, otp="000000")
    assert res_bad.startswith("Error:")
    assert "Invalid or expired 2FA code" in res_bad
