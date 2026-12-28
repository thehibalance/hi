# RUBRIC: how each signal is scored

Spec version: **v1.17.0** · Active signals: **16**, of which 11 measure companies today · Not scored: **9**

The records are public. **The points are our judgment**: no outside authority publishes a scale for any of these signals, so none is "grounded" in the sense of reproducing someone else's scale. Where this file and `pipeline/scoring_engine.py` disagree, the code is right and this file is a bug.

## The score

    HI Grade = (sum of measured dimensions + 50) / (number of measured dimensions + 1)

- A dimension is the plain average of its measured signals. Anything not measured is left out.
- A grade needs two measured signals. Ranked lists need three.
- If any measured dimension is under 42, the score is capped at 50.
- Each dimension is rounded to a whole number first, and the cap and the average use that number. A final score is rounded up only from .6.

Median coverage is **4/16**: the median company has 4 of the 16 signals measured.

## Signals that measure companies

Company counts are from December 28, 2026, out of 1,042.

### H.1 Workers for its sales

Sales per worker, against the middle company in the same industry.

- **Rule:** 50, plus or minus 15 points for each doubling of workers per dollar of sales. Range 20 to 80.
- **Source:** SEC annual reports; the worker count is the one the report states, part-time included, for about three in four companies; the others use Yahoo Finance
- **Companies measured:** 984
- **Limits:** Not measured: a company with under $10,000 in sales per worker, one that spends half its sales or more on research, one whose SEC and Yahoo figures differ by more than 2.5 times, or one whose report leaves out a large seasonal staff. An industry needs 8 companies; below that, the middle of all companies is used.

### U.1 Complaint relief

How often customers who complain to the CFPB get relief, against the average for the same products.

- **Rule:** 50, plus or minus 1 point for each percentage point above or below that average. Range 25 to 85.
- **Source:** CFPB complaint database
- **Companies measured:** 27
- **Limits:** Mostly banks and lenders. Needs at least 100 complaints in three years; fewer is not treated as a good record.

### U.2 Worker injuries

Injuries that kept people off the job or on lighter duty, against the rate expected for the same type of work and size of site.

- **Rule:** 50, minus 25 points for each doubling of the expected rate. A lower rate earns a quarter of that. Range 5 to 60.
- **Source:** OSHA Form 300A for 2024; expected rates from the Bureau of Labor Statistics
- **Companies measured:** 264
- **Limits:** Credit stops at 60 because a low number can also mean injuries went unreported. US sites that must report only.

### U.6 Worker pay

What the median worker is paid, against the middle company in the same industry.

- **Rule:** 50, plus or minus 15 points for each doubling. Range 20 to 80.
- **Source:** SEC proxy statements
- **Companies measured:** 892
- **Limits:** Used only when the pay figures reproduce the ratio the company itself states. Part-time and overseas workers are counted, as the SEC requires. An industry needs 5 companies. CEO pay is shown, not scored.

### M.1 Complaint volume

CFPB complaints for every 10,000 workers, over three years.

- **Rule:** 85 at 30 complaints per 10,000 workers, minus 15 points for each tenfold increase. Very large totals lower it further. Range 20 to 85.
- **Source:** CFPB complaint database
- **Companies measured:** 26
- **Limits:** Same companies and the same 100-complaint minimum as U.1.

### M.2 Data breaches

Accounts exposed in breaches of the company's own website domain.

- **Rule:** 50, minus 5 points for each tenfold more accounts above 1,000, added up over its breaches. A breach counts half as much after 5 years. Range 20 to 50.
- **Source:** Have I Been Pwned
- **Companies measured:** 18
- **Limits:** Only lowers. No breach on record is not measured, because it is not proof that none happened.

### M.3 Taxes paid

Income tax paid for every $100 of profit, over up to five years.

- **Rule:** 50, plus or minus 1 point for each dollar above or below the yardstick: the industry's middle company or the federal $21, whichever is lower. Range 30 to 60.
- **Source:** SEC annual reports
- **Companies measured:** 658
- **Limits:** Not measured: real estate trusts, partnerships, companies with no profit or large losses in the period, and companies whose outside owners hold more than a quarter of the profit.

### A.1 Greenhouse gases

Emissions the EPA has on file, for each dollar of sales, against the middle reporting company in the industry.

- **Rule:** 50, minus 15 points for each doubling above it. Range 20 to 50.
- **Source:** EPA Greenhouse Gas Reporting Program, 2023
- **Companies measured:** 68
- **Limits:** Only lowers. Only large US sites report, so a low figure is shown as a fact and not scored.

### A.3 Toxic releases

Listed toxic chemicals released on site, for each dollar of sales, against the middle reporting company in the industry.

- **Rule:** 50, minus 15 points for each tenfold above it. Range 20 to 50.
- **Source:** EPA Toxics Release Inventory, 2025
- **Companies measured:** 119
- **Limits:** Only lowers, for the same reason as A.1. Pounds are not weighted by how toxic each chemical is.

### N.3 Worker facts shared

How many of ten facts about its workers a company gives in its annual report: turnover, injuries, full and part time, where they work, union coverage, training, starting pay, a survey result, time with the company, and promotion from inside.

- **Rule:** 34, plus 8 points for each fact. The typical company gives 2 and scores 50. Range 34 to 80.
- **Source:** SEC annual reports (10-K)
- **Companies measured:** 946
- **Limits:** Scores whether the fact is given, not whether the number is good. Foreign annual reports have no such section and are not measured.

### N.5 SEC filing record

Reports filed after the SEC deadline, and financial statements the company said should no longer be relied on, over three years.

- **Rule:** 50, minus 10 points for each late report and 20 for each restatement. Range 10 to 50.
- **Source:** SEC filings
- **Companies measured:** 22
- **Limits:** Only lowers. Most companies have a clean record, so a clean record is not counted as measured.

## Active signals that measure nobody yet

| Signal | Why |
|---|---|
| M.4 Product recalls | FDA, NHTSA and CPSC records, once each recall can be matched to the right company. |
| M.5 Political spending | Withheld in December 2026: a lookup that found nothing was being scored as a clean record. |
| A.2 Water | No public source found yet that we may use and that covers more than heavy industry. |
| A.4 Product lifecycle | Repair scores cover about 15 electronics makers, and need permission. |
| N.2 Reporting quality | The disclosure ratings we looked at do not allow this use without permission. |

## Defined, not scored

H.2 Craft, H.3 Human Decision Depth, H.4 CEO Accountability, H.5 Human Augmentation, U.3 Relational Integrity, U.4 Simulated Empathy, U.5 Moral Courage, N.1 AI Disclosure, N.4 Humanwashing Detection. No public record found that measures them for most companies.

## Shown, not scored

People and AI, first on every company page: workers this year and last, job-cut and restructuring notices (8-K, Item 2.05), what the company told the SEC about AI in its own words, and stock buybacks. No label is put on any of them.

For the environment: the share of listed toxic waste a company recycles (EPA Toxics Release Inventory), EPA cases settled with a fine since 2021 (EPA ECHO), money set aside for cleanup (SEC filings), and gifts its foundation made to environmental and animal groups (IRS Form 990-PF). These were matched by hand. A company with no line was not found in that record, which is not a clean record.

Also CEO pay, federal contracts, tax credits and government support, the share of women or minorities a company reports, and EPA figures at or below the typical company.

## Which sources may be scored

A public government record, an open license, or written permission. A missing record must be distinguishable from a good one. Yahoo Finance is an exception we are removing: it still supplies the worker count for about one company in four.

Earlier versions of this file, with the history of each signal, are in the repository's history.

Last updated: December 28, 2026. Spec v1.17.0
