// The invented people of the demo: the same as in demo.py and samples.py. tests/parity.spec.ts compares them with the
// real API. Addresses and networks are reserved for documentation (RFC 5737 and 5398).
import type { Outcome, ScenarioName } from "../api";
import type { Seen } from "./score";

const login = (ip: string, country: string, asn: number, device: string, os: string, browser: string) => ({
  ip, country, asn, device, os, browser,
});

export const USUAL = login("192.0.2.10", "NO", 64496, "desktop", "Windows", "Chrome");
const COPIED: Seen = { ...USUAL, ip: "198.51.100.20", asn: 64497 };

export const SCENARIOS: Record<ScenarioName, { seen: Seen; wrongPasswords?: number }> = {
  usual: { seen: USUAL },
  new_country_known_device: { seen: { ...USUAL, ip: "203.0.113.30", country: "BR", asn: 64498 } },
  new_device_at_home: { seen: { ...USUAL, device: "mobile", os: "iOS", browser: "Mobile Safari" } },
  copied_device: { seen: COPIED },
  password_guessing_then_copied_device: { seen: COPIED, wrongPasswords: 5 },
};

export const PROVIDERS: Record<number, string> = {
  64496: "Testfjord Broadband", 64497: "Demohavn Mobile", 64498: "Exemplo Telecom",
  64500: "Eksempel Fiber", 64501: "Exempel Mobil", 64502: "Eksempel Bredband", 64503: "Demohavn Cable",
  64504: "Esimerkki Netti", 64505: "Ejemplo Telecom", 64506: "Testkaffe Wi-Fi",
};

const ABROAD: Partial<Seen> = { ip: "203.0.113.77", country: "ES", asn: 64505 };
const NEW_WIFI: Partial<Seen> = { ip: "198.51.100.61", asn: 64506 };
const NEW_PHONE: Partial<Seen> = { device: "mobile", os: "Android", browser: "Chrome Mobile" };

interface Sample {
  name: string;
  usual: Seen;
  every: number; // about how many hours between two usual logins
  last: number; // hours since the latest usual login
  odd: [hoursAgo: number, change: Partial<Seen>, end: Outcome][];
}

export const SAMPLES: Sample[] = [
  { name: "sample-ada", usual: login("192.0.2.21", "NO", 64500, "desktop", "Windows", "Edge"), every: 6, last: 1.137,
    odd: [[5.219, ABROAD, "succeeded"]] },
  { name: "sample-bo", usual: login("192.0.2.34", "SE", 64501, "mobile", "iOS", "Mobile Safari"), every: 6, last: 0.824,
    odd: [[2.408, NEW_WIFI, "succeeded"], [9.713, {}, "wrong_password"], [9.704, {}, "succeeded"]] },
  { name: "sample-chen", usual: login("192.0.2.47", "NO", 64500, "desktop", "Mac OS X", "Safari"), every: 18, last: 2.351,
    odd: [[7.926, { ...ABROAD, ...NEW_PHONE }, "waiting_for_code"]] },
  { name: "sample-dina", usual: login("192.0.2.58", "DK", 64502, "desktop", "Windows", "Firefox"), every: 6, last: 1.572,
    odd: [[3.341, NEW_PHONE, "succeeded"], [14.118, { browser: "Chrome" }, "succeeded"]] },
  { name: "sample-emil", usual: login("192.0.2.63", "NO", 64503, "mobile", "Android", "Chrome Mobile"), every: 6, last: 0.613,
    odd: [
      ...[9.2, 7.5, 6.1, 4.4, 2.8].map((n): Sample["odd"][number] => [11 + n / 60, NEW_WIFI, "wrong_password"]),
      [11.007, NEW_WIFI, "waiting_for_code"],
    ] },
  { name: "sample-fay", usual: login("192.0.2.70", "FI", 64504, "desktop", "Ubuntu", "Firefox"), every: 24, last: 2.945,
    odd: [[13.032, {}, "succeeded"]] },
];
