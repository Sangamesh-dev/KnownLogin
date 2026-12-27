# Data card

We used this data to compare the four methods in the [model card](MODEL_CARD.md). The app does not use it. Its demo users and their logins are invented.

## Source and licence

| | |
|---|---|
| Name | Login Data Set for Risk-Based Authentication |
| Authors | Stephan Wiefling, Paul René Jørgensen, Sigurd Thunem and Luigi Lo Iacono |
| Where | [Zenodo record 6782156](https://doi.org/10.5281/zenodo.6782156) |
| Paper | [Pump Up Password Security!](https://doi.org/10.1145/3546069), ACM Transactions on Privacy and Security, 2022 |
| Licence | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| MD5 of the zip file | `cc1b1078b3929650e6c08678caffcc57` |

The dataset is not in this repository. We changed nothing in the original file.

## What is in it

- 31,269,264 logins of 4,304,857 users: 12,541,442 successful and 18,727,822 failed.
- They run from February 2020 to 28 February 2021.
- Each has a time, IP address, country, region, city, network, browser text, system, browser, type of device, round-trip time and result, and two labels: attack IP and account takeover.

We used only logins before 1 December 2020, in three parts by time: train, then validation from 11 August 2020, then test from 12 October 2020. The parts are frozen in [configs/split.json](configs/split.json).

## The data is synthesized

It imitates the logins of a large online service in Norway. **The authors call the values "totally artificial"** and say not to use the data in production systems.

- How often each value appears, for one user and for all, is the same as in the original.
- IP addresses, browser texts and round-trip times were generated at random. The times of the logins contain randomness.
- The authors say the users had agreed to research, and that nobody can be recognised in the published data. We did not check either.

## The labels

- **141 takeovers of 138 users.** 140 were successful, and 86 of those had an earlier successful login.
- The incident response team of the service identified them. We do not know how, or how many they missed. A login without the label is not proof of a real user.
- **The labels stop on 23 November 2020, but the logins go on for three more months.** Missing labels are the likely reason. We cannot prove it.
- Our first plan used all the data, and its test part then held no takeover at all. So we cut off everything from 1 December 2020. We made this choice after seeing the counts, which is weaker than choosing before.
- The final test part holds 16 successful takeovers, 11 of them with login history. That is few.
- We never trained on the labels. They were only used to score finished methods. We did not use the attack IP label at all.

## Known problems

- **One account has 14,025,899 rows, 44.9% of the file,** and only 4 successful logins. We kept it.
- 1,457,824 rows have a made-up network number (500000 or more), and 7,291,335 have an IP address that starts with 10. The authors explain both.
- The round-trip time is missing in 29,993,329 rows, so we did not use it.
- The type of device is missing in 1,526 rows and "unknown" in 867,371. The system is "Other" in 2,883,889. We never count an unknown value as new.
- Region and city do not fit the real places, as the authors say. We did not use them.
- 1,707,596 users have only one login, so there is nothing to compare it with. 1,000,355 never logged in successfully.
- The totals in the dataset's own README differ from what we counted. We use our counts.

## Possible bias

- **One service, one country, one year.** Habits elsewhere differ, and much of the time falls in the pandemic, when people travelled less.
- **The labels show what was noticed.** Logins from abroad stand out more. A quiet thief from the same country may be missing, and this would favour rules that look at the country.
- **Some people look unusual more often:** those who travel, share a device, use a VPN or change devices. They get more questions. The data says nothing about age, gender or income, so we could not check who is affected.
- **Simulated attacks are our own idea of a thief.** We built 9,997 complete sets for the test by copying addresses and devices from other users in the same data. Real thieves may behave differently.

## Do not use it for

- Running or training a system that protects real accounts
- Finding out who someone is, or where they were
- Claims about how many real takeovers a method stops
