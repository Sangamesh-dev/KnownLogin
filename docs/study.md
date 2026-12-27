# The study: rules against machine learning

This page has the details behind the results in the [README](../README.md#why-the-simple-rules-stayed), and the commands to repeat them. All tables are in the [model card](../MODEL_CARD.md).

The work has five parts, called stages: is the dataset good enough (1), rules against a Freeman-style score (2), two ML models and one final test (3), a login API (4) and the web app (5). In file names, reports and older documents, "week 1" to "week 5" are only the names of these stages. They are not lengths of time.

## Results

- **Stage 1** ended in **FIX**: the project continues, with limits on what it can claim. [Report](../reports/week1.md)
- **Stage 2**, on simulated attacks in the validation period: the Freeman-style score caught 40.0% on average over attack types A to C and the rules 33.6%, at a slightly lower challenge rate. Neither catches an attacker who copies the victim's country and device. [Report](../reports/week2.md)
- **Stage 3**: the rules stay live. XGBoost caught more simulated attacks in the test period (58.1% on average over types A to C, against 32.8%, or 56.1% when it may ask for as many codes as the rules). But it caught only 4 of the 16 labelled takeovers, against 9 for the rules. Of the 11 with login history, that is 4 and 9 of 11. The other five were first logins, which no method can compare with anything. This is too few to prove which is better in the real world. [Report](../reports/week3.md)

What was fixed before the results: the [evaluation plan](evaluation-plan.md), the [decision rule for ML](decision-rule.md) and the cutoffs in `configs/split.json`. A test fails if the cutoffs change. The live rules, with version, threshold and hash, are in `models/live/`.

## Where live differs from what we tested

The live rules and scores equal the offline code exactly, and a test checks this on random histories. But what goes in is different:

- **Only fully completed logins enter the history.** In the dataset, every successful login did.
- **Old logins are deleted after 90 days.** In our tests every earlier login counted, so we have no numbers for this.
- **Takeovers can be removed from the history.** In the dataset they stayed.
- **The live device parser is different.** On 100,000 train logins it agreed with the dataset on 91.6% of device types, 96.6% of systems and 62.7% of browsers (`scripts/check_device_parser.py`).
- Country and network come from DB-IP, not from the dataset's source.
- Rate limits stop many wrong passwords before they are counted.

**So our measured results may not carry over exactly.** They come from artificial data, and this API has never seen real users.

## Data

Login Data Set for Risk-Based Authentication, Zenodo record 6782156.
**The dataset is not included in this repository.** It has its own licence, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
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

## Setup for stages 1 to 3 (Windows, PowerShell, Python 3.12)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## Run stage 1

```powershell
.\.venv\Scripts\python.exe -m knownlogin.audit            # check MD5, convert to Parquet, audit
.\.venv\Scripts\python.exe -m knownlogin.audit --sample   # 1% of users, used by the tests
.\.venv\Scripts\python.exe -m knownlogin.split            # recount and check the frozen cutoffs
.\.venv\Scripts\python.exe -m knownlogin.features         # 12 features, train and validation only
.\.venv\Scripts\python.exe -m knownlogin.rules            # threshold and challenge rates
.\.venv\Scripts\python.exe -m pytest
```

The first step needs about 18 GB of free disk space for a short time. DuckDB is limited to 6 GB of memory.

## Run stage 2

Needs the stage 1 results above.

```powershell
.\.venv\Scripts\python.exe -m knownlogin.simulate   # build simulated attacks and check them for fingerprints
.\.venv\Scripts\python.exe -m knownlogin.compare    # rules against the Freeman-style score
```

## Run stage 3

Needs the stage 1 and 2 results above. The test period has already been opened once, with commit `4118a22`. To repeat it, check out `1b36c78` first. On later commits the final test would rewrite `models/live/`, and the API would refuse to start.

```powershell
.\.venv\Scripts\python.exe -m knownlogin.tune               # 24 settings, validation only
.\.venv\Scripts\python.exe -m knownlogin.final --rehearse   # the final test code, on validation
.\.venv\Scripts\python.exe -m knownlogin.final --open-test  # the final test and the decision
.\.venv\Scripts\python.exe -m knownlogin.walkforward        # June to November, month by month
```
