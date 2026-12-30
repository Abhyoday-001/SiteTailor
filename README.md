# SiteTailor

**Your website, made to measure. No code to write.**

[![Tests](https://github.com/Yagnik-Trivedi/SiteTailor/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Yagnik-Trivedi/SiteTailor/actions/workflows/tests.yml) [![MIT licence](https://img.shields.io/badge/licence-MIT-blue)](LICENSE) [![Good first issues](https://img.shields.io/github/issues/Yagnik-Trivedi/SiteTailor/good%20first%20issue?label=good%20first%20issues&color=0e8a16)](https://github.com/Yagnik-Trivedi/SiteTailor/labels/good%20first%20issue)

SiteTailor turns a short description of a business into a finished website, using a small AI model on your own computer. You choose between three designs, approve one, ask for changes in plain words, and save the result as a folder you can put online.

![Choosing between three designs in the studio](docs/images/studio-designs.png)

It works like a tailor:

| A tailor | SiteTailor |
|---|---|
| Takes your measurements | Asks about your business |
| Shows you styles | Shows three designs |
| Waits for your yes before cutting | Builds only after you approve |
| Checks the fit | Checks accessibility, speed, links and security |
| Does alterations | Makes the changes you ask for, with undo |

- **Private.** The studio and the AI model run on your computer. Nothing is uploaded unless you upload it.
- **Honest.** A page may only say what you wrote. Invented addresses, prices and reviews are rejected by code, not by a polite request to the model.
- **Yours.** The result is ordinary web pages. No account, no lock-in, no monthly fee to us.

## Try it (no AI model, no graphics card)

You need [Python 3.11+](https://www.python.org/downloads), [Node.js 22.23.4+](https://nodejs.org), [git](https://git-scm.com) and an internet connection.

```bash
git clone https://github.com/Yagnik-Trivedi/SiteTailor.git sitetailor
cd sitetailor
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
npm ci --prefix tools/node         # the tools that check the finished site
sitetailor doctor                  # says what is missing and how to fix it
sitetailor studio                  # opens in your browser: press "Try the demo bakery"
```

The demo replays answers the model gave earlier for a made-up bakery. The approval, the build, the checks and the changes are real. Stuck? See [docs/setup.md](docs/setup.md).

## Make a site for your own business

Install [Ollama](https://ollama.com/download), start it, then:

```bash
ollama pull qwen3.5:9b             # writing and design; made for 8 GB of graphics memory
ollama pull gemma4:e4b             # design critic and translations
sitetailor studio
```

With less memory, use `ollama pull qwen3.5:4b` and `sitetailor --model qwen3.5:4b studio`.

When the site is ready, press **Save as a folder** and follow [Put it online](docs/put-it-online.md).

## What it can do today

- Business websites with a layout and drawings to match 32 kinds of trade
- Photos, logo, reviews, a menu or price list, project pages, and a searchable list of up to 1000 rows
- An enquiry form that opens the visitor's own e-mail or WhatsApp, so no server is needed
- English, Hindi and Gujarati, with a language switcher
- Changes in plain words, with before and after, and undo. Finished sites can be opened again

**What it cannot do yet:** logins, online payments, bookings or anything else that needs a server. Installing it still takes a terminal. See the [roadmap](ROADMAP.md).

## How well does it work?

Measured in December 2026 with `qwen3.5:9b` on a laptop with 8 GB of graphics memory:

| Test | Result |
|---|---|
| Sites passing every automatic check, 25 made-up businesses | 25 of 25 |
| The same model with one plain prompt, same checks | 0 of 25 |
| Change requests done when the model chooses from our list (12 requests, two tries each) | 18 of 24 |
| The same requests when the model edits the code itself | 6 of 24 |
| Change requests done with the smaller `qwen3.5:4b` | 10 of 24 |

Passing checks is not the same as beautiful. In comparisons with the websites of five established companies, ours lost on design every time. Better design is a main goal, and a great place to help.

## How it works

```mermaid
flowchart LR
  B[Your description<br/>and photos] --> D[Three designs]
  D --> G{{You approve one}}
  G -->|change it| D
  G -->|approve| A[Pages built from<br/>tested parts]
  A --> C[Checks and repairs]
  C --> S{{Your site}}
  S -->|change request, undo| C
  S --> F[Folder to put online]
```

The model writes and chooses; tested code does the building. That is why a small model is enough. Details: [docs/architecture.md](docs/architecture.md), and what we learned on the way: [docs/learnings.md](docs/learnings.md).

## Contributing

Everyone is welcome, including first-time contributors. You can work on most issues with only the demo. Start with [CONTRIBUTING.md](CONTRIBUTING.md). Taking part in Social Winter of Code? Read [docs/swoc.md](docs/swoc.md).

## Commands

```bash
sitetailor studio                  # the app, in your browser, reachable only from this computer
sitetailor demo                    # the demo in the terminal
sitetailor run examples/brief_bakery.json
sitetailor resume <run_id>         # continue where you left off
sitetailor reopen <run_id>         # change a finished site
sitetailor export <run_id>         # save the finished pages in exports/
sitetailor runs                    # recent sites
sitetailor doctor                  # what is missing on this computer
```

## Licence

[MIT](LICENSE). Adapted prompt guidance and other people's work are credited in [THIRD_PARTY.md](THIRD_PARTY.md).
