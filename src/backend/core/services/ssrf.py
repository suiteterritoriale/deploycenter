"""Server-Side Request Forgery (SSRF) protections.

Copied from Messages (core/services/ssrf.py), the IP checks only.
"""

import ipaddress

CLOUD_METADATA_IPS = frozenset({"169.254.169.254", "fd00:ec2::254"})


class SSRFValidationError(Exception):
    """Raised when a URL or hostname fails SSRF validation."""


def _check_ip(ip_addr: ipaddress._BaseAddress, hostname: str) -> None:
    # Check specific categories before is_private: in Python's ipaddress
    # module, loopback/link-local/etc. are subsets of is_private, so checking
    # is_private first would mask the more informative error.
    if str(ip_addr) in CLOUD_METADATA_IPS:
        raise SSRFValidationError(f"{hostname} resolves to cloud metadata endpoint")
    if ip_addr.is_loopback:
        raise SSRFValidationError(f"{hostname} resolves to loopback address")
    if ip_addr.is_link_local:
        raise SSRFValidationError(f"{hostname} resolves to link-local address")
    if ip_addr.is_multicast:
        raise SSRFValidationError(f"{hostname} resolves to multicast address")
    if ip_addr.is_reserved:
        raise SSRFValidationError(f"{hostname} resolves to reserved address")
    if ip_addr.is_private:
        raise SSRFValidationError(f"{hostname} resolves to private IP address")
    # Catch-all for anything not globally routable that the specific checks
    # above miss, notably shared address space / CGNAT (100.64.0.0/10), which
    # is neither is_private nor is_reserved in Python's ipaddress module.
    if not ip_addr.is_global:
        raise SSRFValidationError(f"{hostname} resolves to non-global address")


def assert_public_ip(ip: str, hostname: str = "") -> None:
    """Raise ``SSRFValidationError`` unless ``ip`` is a public address."""
    try:
        ip_addr = ipaddress.ip_address(ip)
    except ValueError as exc:
        raise SSRFValidationError(f"Invalid IP address {ip!r}") from exc
    _check_ip(ip_addr, hostname or ip)
