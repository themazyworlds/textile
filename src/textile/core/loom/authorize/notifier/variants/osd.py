"""Desktop OSD Notifier for 2FA Challenges via desktop-notifier."""

from __future__ import annotations

import asyncio
import contextlib
import threading

from desktop_notifier import DesktopNotifier, Urgency

from textile.core.loom.authorize.notifier.protocol import Notifier


class DesktopOSD(Notifier):
    """Displays 2FA TOTP code on desktop screen via native D-Bus desktop-notifier."""

    def notify_challenge(
        self, code: str, strand_name: str, reason: str | None = None
    ) -> None:
        async def _send() -> None:
            with contextlib.suppress(OSError, RuntimeError):
                notifier = DesktopNotifier(app_name="Textile")
                msg = (
                    f"Strand: {strand_name}\nReason: {reason}"
                    if reason
                    else f"Strand: {strand_name}"
                )
                await notifier.send(
                    title=f"Textile 2FA: {code}",
                    message=msg,
                    urgency=Urgency.Critical,
                    timeout=30,
                )

        try:
            asyncio.get_running_loop()
            thread = threading.Thread(target=lambda: asyncio.run(_send()))
            thread.start()
            thread.join(timeout=1.0)
        except RuntimeError:
            with contextlib.suppress(OSError, RuntimeError):
                asyncio.run(_send())


__all__ = [
    "DesktopOSD",
]
