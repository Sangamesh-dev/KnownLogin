# 1. Rules instead of machine learning

**Status:** accepted in stage 3, December 2026

**Choice:** Seven simple rules decide which logins need a code. XGBoost, Isolation Forest and a Freeman-style score do not go live.

**Reason:** We set the [decision rule](../decision-rule.md) before the final test. A new method had to catch at least as many labelled takeovers as the rules. The rules caught 9 of 16 (9 of the 11 with login history) and XGBoost 4. An analyst can also see exactly why a login was asked for a code.

**Downside:** XGBoost caught more simulated attacks: 58.1% against 32.8% on average for types A to C. The rules caught only 0.4% of thieves who copied the device (type C). The data is synthesized and the cases are few, so this does not prove that rules are better.

**When to change it:** When there are many more labelled takeovers from a real service, and a new test period that nobody has looked at. The decision rule would again be set first.
