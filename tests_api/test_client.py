"""Reading the IP, country, network and device of a request."""

from ipaddress import ip_network
from pathlib import Path

import duckdb
import pytest

from knownlogin import features
from knownlogin_api import client

PROXIES = [ip_network("10.0.0.0/8"), ip_network("fd00::/8")]
CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/126.0.0.0 Safari/537.36")
IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
          "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1")
IPAD = ("Mozilla/5.0 (iPad; CPU OS 13_3 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/13.0.4 Mobile/15E148 Safari/604.1")
REAL = Path("data/processed/full/events.parquet")


# --- which address made the request ---

@pytest.mark.parametrize("peer, forwarded, expected", [
    ("203.0.113.7", None, "203.0.113.7"),
    # Not one of our proxies: whatever it claims is ignored.
    ("203.0.113.7", "198.51.100.1", "203.0.113.7"),
    ("10.0.0.5", "198.51.100.1", "198.51.100.1"),
    # The client wrote the first entry itself. Only the one our proxy added counts.
    ("10.0.0.5", "1.2.3.4, 198.51.100.1", "198.51.100.1"),
    ("10.0.0.5", "1.2.3.4, 198.51.100.1, 10.0.0.9", "198.51.100.1"),
    ("10.0.0.5", None, "10.0.0.5"),
    ("10.0.0.5", "", "10.0.0.5"),
    # Nonsense next to our proxy: go no further back than the last address we can trust.
    ("10.0.0.5", "1.2.3.4, nonsense", "10.0.0.5"),
    ("fd00::1", "2001:DB8:0::1", "2001:db8::1"),
    # The same IPv4 address must not look new because it arrived in IPv6 form.
    ("::ffff:203.0.113.7", None, "203.0.113.7"),
    ("::ffff:10.0.0.5", "198.51.100.1", "198.51.100.1"),
])
def test_only_a_configured_proxy_can_name_the_client(peer, forwarded, expected):
    assert client.client_ip(peer, forwarded, PROXIES) == expected


@pytest.mark.parametrize("ip, counted_as", [
    ("192.0.2.1", "192.0.2.1"), (None, "None"),
    ("2001:db8:1:2::1", "2001:db8:1:2::/64"), ("2001:db8:1:2:ffff::9", "2001:db8:1:2::/64"),
    ("2001:db8:1:3::1", "2001:db8:1:3::/64"), ("fe80::1%eth0", "fe80::/64"),
])
def test_one_ipv6_network_counts_as_one_address_in_the_limits(ip, counted_as):
    assert client.limit_key(ip) == counted_as


def test_without_configured_proxies_the_header_is_never_used():
    assert client.client_ip("127.0.0.1", "198.51.100.1", []) == "127.0.0.1"


def test_a_connection_without_a_usable_address_is_unknown():
    assert client.client_ip("testclient", "198.51.100.1", PROXIES) is None


# --- country and network ---

class FakeReader:
    def __init__(self, data):
        self.data = data

    def get(self, ip):
        return self.data.get(ip)


LOOKUP = client.IpLookup(
    countries=FakeReader({"203.0.113.7": {"country": {"iso_code": "NO"}},
                          "198.51.100.1": {"continent": {"code": "EU"}}}),
    networks=FakeReader({"203.0.113.7": {"autonomous_system_number": 2119,
                                         "autonomous_system_organization": "Telenor"}}))


def test_country_and_asn_come_from_the_local_files():
    assert LOOKUP.find("203.0.113.7") == ("NO", 2119)


def test_the_provider_name_is_only_given_for_the_saved_network():
    assert LOOKUP.provider("203.0.113.7", 2119) == "Telenor"
    for ip, asn in ((None, 2119), (None, None), ("203.0.113.7", 1), ("192.168.1.4", 2119), ("192.168.1.4", None)):
        assert LOOKUP.provider(ip, asn) is None


@pytest.mark.parametrize("ip", [None, "198.51.100.1", "192.168.1.4", "127.0.0.1"])
def test_an_address_without_a_country_is_unknown(ip):
    assert LOOKUP.find(ip) == (None, None)


@pytest.mark.parametrize("missing", ["country.mmdb", "asn.mmdb"])
def test_missing_ip_files_stop_startup(tmp_path, monkeypatch, missing):
    for name in {"country.mmdb", "asn.mmdb"} - {missing}:
        (tmp_path / name).touch()
    monkeypatch.setattr(client.maxminddb, "open_database", lambda path: path.read_bytes())
    with pytest.raises(client.IpFileError, match=missing):
        client.open_lookup(tmp_path / "country.mmdb", tmp_path / "asn.mmdb")


def test_a_broken_ip_file_stops_startup(tmp_path):
    for name in ("country.mmdb", "asn.mmdb"):
        (tmp_path / name).write_bytes(b"not a database")
    with pytest.raises(client.IpFileError, match="country.mmdb"):
        client.open_lookup(tmp_path / "country.mmdb", tmp_path / "asn.mmdb")


# --- device ---

@pytest.mark.parametrize("agent, expected", [
    (CHROME, ("desktop", "Windows", "Chrome")),
    (IPHONE, ("mobile", "iOS", "Mobile Safari")),
    (IPAD, ("tablet", "iOS", "Mobile Safari")),
    ("Googlebot/2.1 (+http://www.google.com/bot.html)", ("bot", None, "Googlebot")),
    # Unknown never counts as new, so every part must be None and not "Other".
    ("curl/8.0", (None, None, "curl")),
    ("nonsense", (None, None, None)),
    ("", (None, None, None)), ("   ", (None, None, None)), (None, (None, None, None)),
])
def test_device_from_the_user_agent(agent, expected):
    assert client.device(agent) == expected


def test_a_browser_update_is_the_same_browser():
    assert client.device(CHROME) == client.device(CHROME.replace("126.0", "131.2"))


def test_a_huge_user_agent_is_cut_before_parsing(monkeypatch):
    seen = []
    parse = client.user_agents.parse
    monkeypatch.setattr(client.user_agents, "parse", lambda text: seen.append(len(text)) or parse(text))
    client.device("A" * 1_000_000)
    assert seen == [client.MAX_USER_AGENT]


# --- the same cleaning as the offline code ---

MESSY = ["", " ", "-", " - ", "Other", "other ", "OTHER", "Unknown", "unknown thing", "NO", " NO ",
         "iOS 13.4", "Windows 10", "Windows XP", "134", " 134 Browser 1.0", "Chrome Mobile 46.0.2490",
         "Unknown Mac OS X 11_6_3 Browser", "Other 1.0.0.31", "Mac OS X 10.14.6", "Chrome  70.1",
         "K-Meleon 1.5", "\tChrome 70", "Chrome\t70.0", "Opera Mini 4.1 beta", "IE 7", "2 3 4", None,
         "Édge 5", "Chrome\u00a070", "\u00a0NO", "X\n12", "a 1\nb", "a 1\n", *(f"{s}NO{s}" for s in client.SPACES), "\u200bNO", "\x0bNO 7"]


def offline(values, sql):
    con = duckdb.connect()
    con.execute("CREATE TABLE t (i INTEGER, v VARCHAR, device VARCHAR)")
    con.executemany("INSERT INTO t VALUES (?, ?, 'mobile')", list(enumerate(values)))
    return [v for (v,) in con.execute(f"SELECT {sql} FROM t ORDER BY i").fetchall()]


def test_cleaning_equals_the_offline_sql_on_messy_values():
    assert [client.known(v) for v in MESSY] == offline(MESSY, features.known_sql("v"))
    assert [client.family(v) for v in MESSY] == offline(MESSY, features.family_sql("v"))


@pytest.mark.skipif(not REAL.exists(), reason="needs the research dataset")
@pytest.mark.parametrize("column", ["os", "browser", "country", "device"])
def test_cleaning_equals_the_offline_sql_on_every_real_value(column):
    values = [v for (v,) in duckdb.connect().execute(
        f"SELECT DISTINCT {column} FROM '{REAL.as_posix()}' ORDER BY 1").fetchall()]
    assert len(values) > 4
    clean, sql = ((client.family, features.family_sql) if column in ("os", "browser")
                  else (client.known, features.known_sql))
    assert [clean(v) for v in values] == offline(values, sql("v"))
