<div align="center">

<img src="https://raw.githubusercontent.com/thehibalance/hi/main/docs/logo-512.png" width="120" alt="HI."/>

# Human kind?

**Look up a company. See what the public record says about how it treats people.**

[![License](https://img.shields.io/badge/license-AGPL--3.0%20%2B%20Apache%202.0-blue.svg)](LICENSE)
[![Spec](https://img.shields.io/badge/spec-v1.17.0-1B3A5C.svg)](https://thehibalance.org/#methodology)
[![API](https://img.shields.io/badge/API-live-16A34A.svg)](https://api.thehibalance.org)
[![Chrome](https://img.shields.io/badge/Chrome-Extension-C49B20.svg)](https://chromewebstore.google.com/detail/cpahbhdlmeinoaffjcpnnofgebcblkhg)
[![iOS](https://img.shields.io/badge/iOS-App%20Store-000.svg)](https://apps.apple.com/app/hi/id6761270596)

**[thehibalance.org](https://thehibalance.org)** · No AI in the scoring · Open source

</div>

---

## What is HI Grade™?

A score from 0 to 100 for how a company treats people, built from public records: worker pay, injuries, taxes paid, pollution, data breaches, consumer complaints and late SEC reports.

- **6 sources feed today's scores.** Every score shows its facts, a link to each record and the arithmetic.
- **What we cannot measure is left out** and labeled "Not measured". The median company has real data behind **4 of 16** signals.
- **No AI in the scoring.** The same records always give the same score.
- **No company can pay** for a score or to change one.

## Try it

```bash
curl https://api.thehibalance.org/api/v1/score/ticker/COST
```

No key needed. Look at `reasons` and `score_math` in the answer. Or use the [website](https://thehibalance.org), the [Chrome extension](https://chromewebstore.google.com/detail/cpahbhdlmeinoaffjcpnnofgebcblkhg) or the [iPhone app](https://apps.apple.com/app/hi/id6761270596).

## The five dimensions

| | Dimension | Signals measured today |
|---|---|---|
| **H** | Human Consciousness | Workers for its sales |
| **U** | Understanding & Empathy | Complaint relief, Worker injuries, Worker pay |
| **M** | Moral & Ethical Conduct | Complaint volume, Data breaches, Taxes paid |
| **A** | Alive & Environmental | Greenhouse gases, Toxic releases |
| **N** | Natural Transparency | Worker facts shared, SEC filing record |

The score averages the measured dimensions and one neutral 50. If any measured dimension is under 42, the score is capped at 50.

- [RUBRIC.md](RUBRIC.md): the exact rule, source and limits of every signal
- [METHODOLOGY.md](METHODOLOGY.md): the method in one page

## Run it yourself

The pipeline runs every night in GitHub Actions (`.github/workflows/daily-pipeline.yml`) and publishes to `pipeline/data/scores/all_scores.json`. To recompute the scores from the published data:

```bash
git clone https://github.com/thehibalance/hi.git
cd hi/pipeline
pip install -r ../requirements.txt
python3 scoring_engine.py --output /tmp/scores
python3 publish_coverage.py /tmp/scores/all_scores.json
```

| Folder | What is in it |
|---|---|
| `pipeline/` | Data collection, scoring engine, API server |
| `docs/` | The website |
| `human-edge/` | The browser extension |
| `ios/` | The iPhone app and widget |

## Found a mistake?

Email hi@thehibalance.org with the company, the fact and a link to the public record that corrects it. For a security problem, see [SECURITY.md](SECURITY.md). To contribute, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Two licenses, set out in [LICENSE](LICENSE): AGPL-3.0 for the scoring code (`pipeline/`) and the app (`ios/`), so anyone who runs a changed version as a service must share its source, and Apache 2.0 for the extension (`human-edge/`), the website (`docs/`) and other tools. HI Grade™ and The HI Balance™ are trademarks of Morf Innovations LLC. Patent pending. Scores are computed from public records and are not financial or legal advice.
