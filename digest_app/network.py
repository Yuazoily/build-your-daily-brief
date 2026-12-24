from __future__ import annotations

import logging
import socket
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit


LOGGER = logging.getLogger(__name__)


def probe_target(url: str) -> tuple[str, int]:
    parts = urlsplit(url)
    host = parts.hostname or "www.baidu.com"
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return host, port


def network_is_available(
    probe_url: str,
    user_agent: str,
    timeout_seconds: int = 5,
) -> bool:
    host, port = probe_target(probe_url)
    try:
        with socket.create_connection((host, port), timeout=timeout_seconds):
            pass
    except OSError:
        return False

    request = urllib.request.Request(
        probe_url,
        headers={"User-Agent": user_agent},
    )
    try:
        with urllib.request.urlopen(
            request, timeout=timeout_seconds
        ) as response:
            response.read(1)
        return True
    except (OSError, urllib.error.URLError):
        return False


def wait_until_available(
    probe_url: str,
    user_agent: str,
    wait_seconds: int,
    interval_seconds: int = 5,
) -> bool:
    if wait_seconds <= 0:
        return network_is_available(probe_url, user_agent)

    deadline = time.monotonic() + wait_seconds
    attempt = 0
    while True:
        attempt += 1
        if network_is_available(probe_url, user_agent):
            LOGGER.info("Network is ready after %s checks.", attempt)
            return True
        if time.monotonic() >= deadline:
            LOGGER.warning(
                "Network did not become ready within %s seconds.",
                wait_seconds,
            )
            return False
        LOGGER.info("Waiting for network readiness (attempt %s).", attempt)
        time.sleep(min(interval_seconds, max(1, deadline - time.monotonic())))
