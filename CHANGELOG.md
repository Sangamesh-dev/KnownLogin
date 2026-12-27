# Changelog

All notable changes are listed here. Version numbers follow [Semantic Versioning](https://semver.org/).

## Unreleased

- A live demo that runs only in the browser, published on GitHub Pages after the tests and security scans have passed.

## 1.0.0 - 2026-12-27

The first public version.

### The app

- A login API that compares each login with the person's earlier ones. Seven rules add points, and from 45 it asks for a code from an authenticator app.
- Temporary locks after five wrong codes, limits on requests, and sessions that end after 30 minutes.
- Demo mode with temporary visitors, five example logins and sample data.
- Normal mode with real accounts and analysts.
- A web app with Try a login, How it works, Live logins, incidents and Model results, in light and dark mode.
- Analyst verdicts and unlocks, in a log that the app cannot edit or delete.
- Privacy: old logins are deleted, and people can download their data, delete their account and sign out everywhere.

### The study

- A check of the research dataset, with the time split frozen before the results.
- Four methods compared on simulated attacks and on labelled takeovers. The rules stayed live.
- Model card, data card and three reports.

### Known limits

- A thief in the same country with a copied device gets in.
- The setup was tested on Windows only, and normal mode only with stand-in files for places and networks.
- See [SECURITY.md](SECURITY.md) for the full list.
