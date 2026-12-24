# Development progress

As of 24 December 2026, version 1.0.

"Built" means it saves real data, checks permissions on the server and was tried in the app.

| Phase in the specification | State | Built | Not built |
|---|---|---|---|
| 0 Discovery and architecture | Done | Architecture, decisions, schema | |
| 1 Secure platform | Mostly done | Separate firms, sign-in, two-step sign-in, sessions, 8 roles with editable permissions, invitations, tamper-evident activity log, notifications, search | Email delivery, self-service password reset, single sign-on |
| 2 Practice management | Mostly done | Clients, onboarding checklist, risk, leads, engagements, tasks with review, time, documents with versions, requests | OCR, e-signature, custom workflow builder |
| 3 Audit Studio | Mostly done | Planning, materiality, risks, procedures, trial balance and ledger import, 15 automated tests, 4 sampling methods, working papers with review and history, observations, report draft, sign-off record, UDIN | Direct Tally, Zoho or SAP connection, confirmations by email |
| 4 Tax and compliance | Partly done | Rule library with approval, compliance calendar, GSTR-2B reconciliation, notices, tracking for income tax, TDS and ROC | Tax computation, return preparation, any filing on government portals |
| 5 Financial intelligence | Partly done | Ratios with formulas, year and month comparison, dashboard, 11 reports in CSV and Excel | Forecasts, custom report builder |
| 6 AI agents | Mostly done | 12 agents, facts shown for every answer, approval before any action, usage and cost record, Claude and Gemini connections | Search by meaning (vector search), voice. The live Claude and Gemini connections have not been tried with a real key |
| 7 Client portal and commercial | Partly done | Portal, invoices, payments received, plans and limits, platform console | Online payments, subscription billing, credit notes, custom domains, WhatsApp |
| 8 Production readiness | Not started | Health check, database migrations, automated tests | Hosting, backups, monitoring, load test, penetration test, malware scanning of uploads |

## Checks made

- 35 automated tests pass on SQLite and on PostgreSQL 18. They cover firm separation, roles, uploads, the audit journey, GST matching, billing and AI approval.
- Every screen was opened as an owner. The main workflows were also run by hand as different roles.
- 15 screens were checked at phone width.
- The app was started from a clean copy with only `run.py`.

## Needs a person's decision

1. **Compliance rules.** The starter due dates are unverified examples. In the demo firm they are approved only so the calendar has content. New firms get them as drafts. A CA must check each one against the official source.
2. **Audit programme and test limits.** Starting points for a CA to review.
3. **AI and client confidentiality.** Decide whether client facts may go to an outside model.
4. **Hosting.** Where client data will be kept, and who can reach it.
