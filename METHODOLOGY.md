# HI Grade™ Methodology

**Document version 1.17.0 · December 28, 2026**

HI Grade scores companies from 0 to 100 on how they treat people, from public records. 6 sources feed today's scores. There is no AI in the scoring, and no company can pay for a score or to change one.

## The five dimensions

| | Dimension | Question | Signals measured today |
|---|---|---|---|
| H | Human Consciousness | How many people does it employ for its sales? | Workers for its sales |
| U | Understanding & Empathy | How does it treat its workers and the customers who complain? | Complaint relief, Worker injuries, Worker pay |
| M | Moral & Ethical Conduct | Does it pay its taxes, protect data and draw few complaints? | Complaint volume, Data breaches, Taxes paid |
| A | Alive & Environmental | What does it release into the air, water and land? | Greenhouse gases, Toxic releases |
| N | Natural Transparency | What does it tell the public, and on time? | Worker facts shared, SEC filing record |

We look for 16 signals. For the median company, only **4 of those 16** are measured. The rule, source and limits of each are in [RUBRIC.md](RUBRIC.md).

## The math

    (H 50 + U 42 + M 49 + N 50 + 50) / 5 = 48        Coca-Cola, December 28, 2026

Each letter is the average of that dimension's measured signals. The extra 50 keeps a score that rests on little data near the middle. If any measured dimension is under 42, the score is capped at 50. Fewer than two measured signals means no score.

## The Balanced Board

A company makes the Balanced Board, and earns a Gold HI Grade, when all five dimensions are measured and each scores 60 or higher. No company does today. A third gate, on momentum, is not applied: its first version counted news keywords and was withheld on December 9, 2026.

## Sources

| Source | Used for |
|---|---|
| SEC filings | Workers for its sales, worker pay, taxes paid, worker facts shared, filing record. Shown, not scored: workers this year and last, job-cut notices, statements about AI, stock buybacks, CEO pay, tax credits and government support |
| OSHA Form 300A, 2024 | Worker injuries |
| EPA Greenhouse Gas Reporting Program, 2023 | Greenhouse gases |
| EPA Toxics Release Inventory, 2025 | Toxic releases |
| CFPB complaint database | Complaint relief, complaint volume |
| Have I Been Pwned (CC BY 4.0) | Data breaches |
| Bureau of Labor Statistics | Expected injury rates |
| Kenneth French Data Library | Industry groups |
| Yahoo Finance | Worker counts for about one company in four; a check on sales |
| USAspending.gov | Federal contracts, shown and not scored |
| EPA enforcement cases (ECHO) | EPA fines, shown and not scored |
| IRS Form 990-PF returns | Foundation gifts to nature and animals, shown and not scored |

## What the score cannot tell you

- Most scores rest on partial data, and 8 in 10 graded companies score between 44 and 53. A gap of a point or two means little.
- The environment is measured for about 1 company in 7.
- Sales per worker also reflects machines and outsourcing. Median pay includes part-time and overseas workers.
- Private companies are mostly not graded.
- Harm claims (settlements, deaths, platform harms) are not published. Earlier versions carried entries made by hand, without a dated public record for each.

## Check a score, or correct one

    curl https://api.thehibalance.org/api/v1/score/ticker/JNJ

The answer has the fact and source behind each signal and the arithmetic. To correct a fact, email hi@thehibalance.org with a link to the public record.

## License

Scoring code: AGPL-3.0. Extension, website and tools: Apache 2.0. See [LICENSE](LICENSE). HI Grade™ and The HI Balance™ are trademarks of Morf Innovations LLC. Scores are computed from public records and are not financial or legal advice.

**HI Grade Methodology v1.17.0**
