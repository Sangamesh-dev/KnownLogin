"""Where a request comes from: IP address, country, network (ASN) and device.

Nothing here reads the request body. The IP is the connection's own, unless that connection comes
from a configured proxy. The device comes from the User-Agent header, the only source there is,
and a client can fake it.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network
from pathlib import Path

import maxminddb
import user_agents

MAX_USER_AGENT = 1000
# What DuckDB's trim() removes: every Unicode space separator, but no tabs or line breaks.
SPACES = " \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u205f\u3000"


class IpFileError(RuntimeError):
    """The country or network file is missing or broken. Normal mode must not start."""


def known(value: str | None) -> str | None:
    """The value, or None if it is empty or a placeholder. Equals known_sql in features.py."""
    text = (value or "").strip(SPACES)
    unknown = text.lower() in ("", "-", "other") or text.lower().startswith("unknown")
    return None if unknown else text


def family(value: str | None) -> str | None:
    """'Chrome Mobile 46.0' becomes 'Chrome Mobile'. Equals family_sql in features.py."""
    return known(re.sub(r"[\t\n\f\r ]+[0-9].*\Z", "", (value or "").strip(SPACES), count=1))


def parse_ip(text: str) -> IPv4Address | IPv6Address | None:
    try:
        ip = ip_address(text.strip())
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def client_ip(peer: str, forwarded_for: str | None,
              proxies: Sequence[IPv4Network | IPv6Network]) -> str | None:
    """The address that made the request.

    Each proxy adds the address it saw to the end of X-Forwarded-For. So read from the end, and
    stop at the first address that is not one of our proxies: a client can write the rest itself.
    """
    ip = parse_ip(peer)
    earlier = (forwarded_for or "").split(",")
    while ip and earlier and any(ip in network for network in proxies):
        before = parse_ip(earlier.pop())
        if before is None:
            break
        ip = before
    return str(ip) if ip else None


def limit_key(ip: str | None) -> str:
    """What the request limits count. One IPv6 customer gets a whole /64 network, so it counts as one address."""
    return str(ip_network(f"{ip.partition('%')[0]}/64", strict=False)) if ip and ":" in ip else str(ip)


@dataclass(frozen=True)
class IpLookup:
    """Country and network from two local files, so no address leaves this server."""
    countries: maxminddb.Reader
    networks: maxminddb.Reader

    def find(self, ip: str | None) -> tuple[str | None, int | None]:
        if ip is None:
            return None, None
        country = (self.countries.get(ip) or {}).get("country", {}).get("iso_code")
        return known(country), (self.networks.get(ip) or {}).get("autonomous_system_number")

    def provider(self, ip: str | None, asn: int | None) -> str | None:
        """The provider's name today. Nothing if the address has moved to another network since."""
        network = (self.networks.get(ip) if ip else None) or {}
        return known(network.get("autonomous_system_organization")) \
            if network.get("autonomous_system_number") == asn else None


def open_lookup(countries: Path, networks: Path) -> IpLookup:
    readers = []
    for path in (countries, networks):
        try:
            readers.append(maxminddb.open_database(path))
        except (OSError, maxminddb.InvalidDatabaseError) as error:
            # Without these files NEW_COUNTRY would silently never fire.
            raise IpFileError(f"cannot read {path}, see docs/guide.md") from error
    return IpLookup(*readers)


def device(user_agent: str | None) -> tuple[str | None, str | None, str | None]:
    """Device type, system and browser. None means unknown, which never counts as new."""
    text = (user_agent or "").strip()[:MAX_USER_AGENT]
    if not text:
        return None, None, None
    agent = user_agents.parse(text)
    kind = next((name for name, matches in (
        ("bot", agent.is_bot), ("tablet", agent.is_tablet), ("mobile", agent.is_mobile),
        ("desktop", agent.is_pc)) if matches), None)
    return kind, family(f"{agent.os.family} {agent.os.version_string}"), \
        family(f"{agent.browser.family} {agent.browser.version_string}")
