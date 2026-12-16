# Quillmargin — complete Full-stack app recipe command-line tool example app

Most open-source command-line tool projects ship a skeleton. **Quillmargin** ships the whole thing: production-ready Full-stack app source, seeded demo data, and a Quillmargin install script that runs in minutes. Quillmargin is a single-file, standard-library-only Python command-line tool for book work: it records vellum-folio condition scores with notes and repeatable repair flags, maintains an ink recipe table with per-batch…. Apache-2.0-licensed — [remix Quillmargin on cenius.ai](https://cenius.ai/marketplace/p/quillmargin?ref=gh&utm_campaign=quillmargin-webapp) for your own branded build.


[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE) ![Stack](https://img.shields.io/badge/Stack-Full--stack%20app-3b82f6) [![Built with cenius.ai](https://img.shields.io/badge/Built%20with-cenius.ai-8b5cf6)](https://cenius.ai)

[![Open in cenius.ai](https://img.shields.io/badge/▶%20Open%20%26%20edit%20in-cenius.ai-8b5cf6?style=for-the-badge)](https://cenius.ai/marketplace/p/quillmargin?ref=gh&utm_campaign=quillmargin-webapp)

> **▶ [Open & edit in cenius.ai](https://cenius.ai/marketplace/p/quillmargin?ref=gh&utm_campaign=quillmargin-webapp)** — one click to an editable workspace: describe changes in plain English, get an instant preview, one-click deploy and host. Modifications made on the platform come with full rebrand & relicense rights.

_Local clone? See [Quick start](#quick-start) below. cenius.ai is the zero-setup path._

## Demo

![Quillmargin demo — recipe command-line tool built with Full-stack app](.github/media/hero.gif)

▶ **[See it in action](https://cenius.ai/marketplace/p/quillmargin?ref=gh&utm_campaign=quillmargin-webapp)** — full demo on the project page · [MP4](.github/media/demo.mp4)

## Screenshots

<img src=".github/media/shot-1.png" width="32%" alt="Quillmargin command-line tool screenshot 1"/> <img src=".github/media/shot-2.png" width="32%" alt="Quillmargin command-line tool screenshot 2"/>

## Features

- Vellum-folio condition field with repair flags
- Ink recipe table with per-batch ingredient weights
- Collation checklist verifying folio order

## Quick start

```bash
./install.sh   # installs dependencies + seeds demo data
```

See [`INSTALL.md`](INSTALL.md) for full setup and usage instructions.

## Architecture

Full-stack app project, delivered as a complete runnable codebase (23 files). Top-level layout: `tests/`. Dependency management and data seeding are both handled by `./install.sh` — run it once, then start the server. Full setup details: [`INSTALL.md`](INSTALL.md).

## Usage guide

Every example below uses the demo passphrase `vellum`, the state file
`./quillmargin_state.json`, and assumes you have run:

```bash
python3 quillmargin.py init --passphrase vellum
```

(If you installed the console script with `bash install.sh`, `quillmargin ...` is equivalent
to `python3 quillmargin.py ...`.)

---

### 1. The passphrase gate

`init` creates the state file and stores **only** a random-salt PBKDF2-HMAC-SHA256 hash of
your passphrase:

```bash
$ python3 quillmargin.py init --passphrase vellum
Quillmargin state file created: quillmargin_state.json
  passphrase  : stored as a salted PBKDF2-HMAC-SHA256 hash, never in plaintext
  mutating    : folio set, recipe add and recipe remove now need --passphrase
  read-only   : folio show, recipe show and collation check need no passphrase
  next        : quillmargin recipe add gum_arabic --weight 12.5 --passphrase <phrase>
```

`init` refuses to overwrite a state file that already exists:

```bash
$ python3 quillmargin.py init --passphrase vellum
error: state file already exists: quillmargin_state.json
  Quillmargin refuses to overwrite an initialised state file; nothing was changed
  keep it, or point elsewhere with --state <path>
  example: quillmargin --state ./other_state.json init --passphrase <phrase>
$ echo $?
2
```

Every command that changes the state (`folio set`, `recipe add`, `recipe remove`) checks the
passphrase. A wrong or missing passphrase produces **one** non-enumerating message and
stores nothing:

_Full guide: [`USAGE.md`](USAGE.md)_

## FAQ

### What does it take to self-host Quillmargin?

Everything you need ships in this repo: clone it, run `./install.sh` to install dependencies and seed demo data, then follow [`INSTALL.md`](INSTALL.md) to start it. No external services required.

### Is it possible to white-label Quillmargin for a client?

White-labeling is supported: fork the MIT-licensed source and rebrand it yourself, or use [cenius.ai](https://cenius.ai/marketplace/p/quillmargin?ref=gh&utm_campaign=quillmargin-webapp) to make changes in a guided workspace — platform modifications come with full rebrand rights.

### What if I want to add features to Quillmargin without coding?

Describe what you want changed on [cenius.ai](https://cenius.ai/marketplace/p/quillmargin?ref=gh&utm_campaign=quillmargin-webapp) — no code editing needed; the platform produces a fresh build you can download and deploy.

### How is Quillmargin built technically?

Quillmargin is a Full-stack app application — and this repository holds the complete, runnable source, not a stripped-down sample. Highlights include collation checklist verifying folio order.

### Is Quillmargin free for commercial use?

It is. Apache-2.0 licensing means you can build a product on it, sell it, or use it inside a company with no fees. Details: [LICENSE](LICENSE).

## License & rebranding

Released under the [Apache License 2.0](LICENSE) (© 2026 Cenius AI) — free for personal and commercial use. The Cenius name/logo are trademarks (see NOTICE).

**Need a customized version?** [Remix this app on cenius.ai](https://cenius.ai/marketplace/p/quillmargin?ref=gh&utm_campaign=quillmargin-webapp) — modifications made on the platform come with **full rebrand & relicense rights** over your derivative.

## Built with cenius.ai

This entire application — code, design, seeded demo data — was generated on **[cenius.ai](https://cenius.ai)** from a plain-English description.

- 🚀 [Build your own app on cenius.ai](https://cenius.ai)
- 🎛️ [Remix Quillmargin on the marketplace](https://cenius.ai/marketplace/p/quillmargin?ref=gh&utm_campaign=quillmargin-webapp) — open it in a workspace, prompt for changes, and ship your own version.

More open-source apps: [the Cenius-ai catalog](https://github.com/Cenius-ai) · [showcase index](https://github.com/Cenius-ai/showcase)
