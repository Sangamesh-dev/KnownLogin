"""Weighted rules. The weights come from docs/threat-model.md, not from takeover labels."""

# (reason code, weight, SQL condition on the features, plain-English reason)
RULES = [
    ("NEW_COUNTRY", 40, "country_share = 0", "First login from this country"),
    ("FAILED_BURST", 25, "fails_1h >= 3 OR fails_24h >= 10", "Many failed attempts just before"),
    ("NEW_DEVICE_TYPE", 20, "new_device_type = 1", "First login from this type of device"),
    ("NEW_NETWORK", 15, "asn_share = 0", "First login through this network provider"),
    ("NEW_SOFTWARE", 15, "new_os = 1 OR browser_share = 0",
     "First login with this operating system or browser"),
    ("NEW_IP", 10, "new_ip = 1", "First login from this IP address"),
    ("UNUSUAL_HOUR", 5, "hour_share < 0.05 AND prior_successes >= 10",
     "Unusual time of day for this user"),
]
MAX_CHALLENGE_RATE = 0.05
