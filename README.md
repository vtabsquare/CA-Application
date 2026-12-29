# VTAB CA360 AI

A practice management, audit and compliance app for Chartered Accountant firms. Version 1.0, a working first release.

## Start it

You need Python 3.11 or newer and, for the first start only, an internet connection.

    python run.py

On Windows, `py run.py` also works. The first start takes a minute or two: it sets up a private Python environment, creates the database, loads a fictional firm and opens the browser at http://localhost:8360. Press Ctrl+C to stop.

| Option | Use |
|---|---|
| `--port 9000` | Use another port |
| `--no-browser` | Do not open the browser |
| `--test` | Run the automated tests |
| `--rebuild-ui` | Rebuild the screens after changing `frontend/` (needs Node.js 20+) |

## Demo sign-ins

The password for all of them is `Demo@12345`. The sign-in page can fill them in for you.

| Person | Email |
|---|---|
| Firm Owner | owner@demo.ca360.test |
| Partner | partner@demo.ca360.test |
| Audit Manager | manager@demo.ca360.test |
| Audit Executive | audit@demo.ca360.test |
| GST Executive | tax@demo.ca360.test |
| Accountant | accounts@demo.ca360.test |
| Client portal | client@demo.ca360.test |
| Platform administrator | admin@demo.ca360.test |
| Owner of a second firm | owner2@demo.ca360.test |

## A ten-minute tour

1. Sign in as **Audit Executive**. Open Audit Studio, then the Sample Industries audit. Under Exceptions, choose Run tests, open an exception and look at its source entries.
2. Open Working papers, WP-002. Edit it, fill in the work done and conclusion, and submit it.
3. Sign in as **Audit Manager** to review it, then as **Partner** to approve it. Nobody can review their own work.
4. As **GST Executive**, open GST and decide each difference. The manager approves.
5. As **Firm Owner**, look at the Dashboard, Billing and the AI Agent Centre.
6. As **Client portal**, upload a requested file.

`samples/` has files you can import yourself: `gl` and `tb` files in Audit Studio under Books, `purchase` and `gstr2b` files in GST for November 2026.

## Connect an AI model (optional)

Without a key the agents still work, using fixed rules, and say so on every result. To use a model:

1. In `.env`, set `AI_PROVIDER=claude` and `ANTHROPIC_API_KEY`, or `AI_PROVIDER=gemini` and `GEMINI_API_KEY`.
2. Restart the app.
3. In Firm settings, allow AI agents to use an outside model. This is off by default because client names and amounts can be sent.

## Start without demo data

In `.env`, set `DEMO_MODE=false`, `ADMIN_EMAIL` and `ADMIN_PASSWORD`, and use a new, empty `DATA_DIR` or database. Sign in as that administrator and add the first firm.

## Use PostgreSQL

Set `DATABASE_URL=postgresql://user:password@host:5432/name` in `.env` and restart. The tables are created for you. Data is not copied from SQLite.

## Before using real client data

This release runs on one computer and has not been checked by a CA, a lawyer or a security tester. Please read [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md) for what is not built, and the go-live list in [documentation/ARCHITECTURE.md](documentation/ARCHITECTURE.md).


## Smart onboarding (document intelligence)

From **Clients → Smart onboarding**, choose up to five KYC documents, then **Analyze and map**. Supported document types include GST registration, GST return headers (including GSTR-1), PAN card, TAN allotment, incorporation certificates, Aadhaar cards for individual KYC, and client information sheets. The review uses document content with filename type hints (never filename-derived values), enhanced OCR when content extraction is incomplete, and excludes unsupported or mismatched sources by default. GST return transaction rows are excluded. Choose a different primary identity to review a separate client; only explicitly reviewed unlinked sources can be included. Aadhaar numbers are not mapped and Aadhaar originals are not saved through this wizard. Digital PDF, Word, Excel, text, CSV, JSON and scanned PDF/JPG/PNG are supported. Local English neural OCR processes images and up to the first three pages of scanned PDFs; source-based field mapping proposes values without calling an external model. No guessing of missing identifiers; review and edit all suggestions, especially conflicts or OCR errors.

The preview is read-only. After ticking the confirmation, save the client profile and attach only included non-Aadhaar documents privately. For an existing client use **Extract documents** on their profile; only nonblank confirmed changes are applied. The normal onboarding checklist, risk assessment and professional activation remain separate. The application checks identifier formats and PAN/GSTIN agreement, not authenticity or official registry status. A fictional demo document can be selected from the wizard.

The saved client master can be reused on engagements and tasks through **Use client defaults**, in GST via saved registrations, and in billing via the selected agreed engagement (service and fee). Review each suggested form before saving. No external LLM key is needed for onboarding; other AI agents remain subject to their original provider configuration. The bundled English OCR model is licensed Apache 2.0 (see backend/app/services/ocr_data).
