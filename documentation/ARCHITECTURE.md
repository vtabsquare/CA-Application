# Architecture and security

## Shape

```
Browser  ->  FastAPI (one Python process)
               |- screens: pre-built Next.js files in web/
               |- /api/v1: sign-in, permissions, business rules
               |- services: import, audit tests, GST matching, compliance dates
               |- ai: agents and model providers (optional)
               |- database: SQLite or PostgreSQL
               '- data/: uploaded files, outside the web folder
```

| Folder | Holds |
|---|---|
| `run.py` | The launcher |
| `backend/app/api` | API routes by area |
| `backend/app/services` | Calculations with no web code |
| `backend/app/ai` | Agents and model providers |
| `backend/app/models.py` | 44 tables, all but a few owned by a firm |
| `backend/migrations` | Database changes |
| `backend/tests` | Automated tests |
| `frontend/src` | Screen source |
| `web` | Built screens |

API reference while the app runs: http://localhost:8360/api/docs

## Main records

```mermaid
erDiagram
  TENANT ||--o{ MEMBERSHIP : has
  USER ||--o{ MEMBERSHIP : has
  TENANT ||--o{ CLIENT : owns
  CLIENT ||--o{ ENGAGEMENT : has
  CLIENT ||--o{ DOCUMENT : has
  CLIENT ||--o{ OBLIGATION : has
  COMPLIANCE_RULE ||--o{ OBLIGATION : creates
  CLIENT ||--o{ IMPORT_BATCH : has
  IMPORT_BATCH ||--o{ LEDGER_ENTRY : contains
  ENGAGEMENT ||--o| AUDIT : has
  AUDIT ||--o{ EXCEPTION : has
  AUDIT ||--o{ SAMPLE : has
  AUDIT ||--o{ WORKPAPER : has
  WORKPAPER ||--o{ REVIEW_NOTE : has
  WORKPAPER ||--o{ WORKPAPER_VERSION : keeps
  AUDIT ||--o{ REPORT : has
  CLIENT ||--o{ GST_RECONCILIATION : has
  CLIENT ||--o{ INVOICE : has
  INVOICE ||--o{ PAYMENT : has
```

## Security controls in place

| Risk | Control |
|---|---|
| One firm sees another's data | Automatic firm filter on every query, a block on cross-firm writes, and tests |
| Staff see clients they should not | Client-level access in addition to roles |
| Stolen password | Argon2 hashing, sign-in throttling, optional two-step sign-in, session list with remote sign-out |
| Requests forged by other websites | Strict same-site cookie, a required request header, content security policy |
| Leaked file links | Links last 5 minutes and work only for the person who asked |
| Harmful uploads | Allowed types, content check, size limit. There is **no malware scan** |
| Self-approval | The person who prepared work cannot review or approve it |
| Edited history | The activity log is hash-linked and can be checked from the screen |
| Instructions hidden in documents | Agents pass document text as data and cannot act without approval |
| Personal data sent to AI | Off by default. PAN, GSTIN, TAN, email, phone and ID numbers are removed. Names and amounts are not |

## Known gaps

- PAN and TAN are hidden on screen but not encrypted in the database.
- PostgreSQL row-level security is not switched on. Separation is enforced in the app.
- Uploaded files are not encrypted by the app.
- There is no automatic deletion schedule or data export for a person's DPDP Act request.

## Go-live list

1. CA review of rules, audit programme, tests and report wording.
2. Legal review of privacy, terms and AI use.
3. Independent security test.
4. PostgreSQL with daily backups and a tested restore.
5. HTTPS in front of the app, with `APP_ENV=production`, `COOKIE_SECURE=true` and `DEMO_MODE=false`.
6. Encrypted storage for the database and files, and malware scanning.
7. Monitoring and error alerts.
