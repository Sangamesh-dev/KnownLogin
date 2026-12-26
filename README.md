# KnownLogin

KnownLogin aims to catch stolen logins without annoying real users.
Week 1 answers one question: can this dataset support that project honestly?

## Data

Login Data Set for Risk-Based Authentication, Zenodo record 6782156, CC BY 4.0.
Download `rba-dataset.zip` yourself and put it in `data/raw/`.
Expected MD5: `cc1b1078b3929650e6c08678caffcc57`.

**The data is artificial.** It was synthesized from real login behaviour. The
authors call the feature values "totally artificial" and say not to use the
dataset in production systems. Results here show whether an approach is
plausible, not how it would perform on real accounts.

Please cite:

> Stephan Wiefling, Paul René Jørgensen, Sigurd Thunem, and Luigi Lo Iacono.
> Pump Up Password Security! Evaluating and Enhancing Risk-Based Authentication
> on a Real-World Large-Scale Online Service. ACM Transactions on Privacy and
> Security (2022). https://doi.org/10.1145/3546069

## Setup (Windows, PowerShell, Python 3.12)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## Run week 1

```powershell
.\.venv\Scripts\python.exe -m knownlogin.audit            # check MD5, convert to Parquet, audit
.\.venv\Scripts\python.exe -m knownlogin.audit --sample   # 1% of users, used by the tests
.\.venv\Scripts\python.exe -m knownlogin.split            # recount and check the frozen cutoffs
.\.venv\Scripts\python.exe -m knownlogin.features         # 12 features, train and validation only
.\.venv\Scripts\python.exe -m knownlogin.rules            # threshold and challenge rates
.\.venv\Scripts\python.exe -m pytest
```

The first step needs about 18 GB of free disk space for a short time. DuckDB is limited to 6 GB of memory.

## Results so far

Week 1 ended in **FIX**: the project continues, with limits on what it can claim. Detection has not been measured yet.

- [Week 1 report](reports/week1.md)
- [Threat model](docs/threat-model.md)
- [Evaluation plan](docs/evaluation-plan.md)

The approved cutoffs are frozen in `configs/split.json`, and a test fails if they change.
