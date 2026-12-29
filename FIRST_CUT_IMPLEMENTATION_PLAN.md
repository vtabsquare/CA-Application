# VTAB CA360 AI — First Cut Implementation Plan (Phase-by-Phase)

> **Scope:** Build and demonstrate the **First Cut (Working MVP)** of **VTAB CA360 AI** using **100% Free (₹0)** tools and services.
> **Demo Mode:** **Local only** (`http://localhost:8360`) — **No cloud deployment** required for the first cut.
> **Reference Base:** Existing FastAPI + Next.js + SQLite/PostgreSQL codebase (`run.py`).

---

## Goal of the First Cut

Deliver a clean, working end-to-end demo that proves:
1. **Role-based portals** work securely (Firm Staff Portal, Client Portal, Platform Admin Console).
2. **Core AI Agent Pipeline** works in the background with **no hallucinations** (Fact Collector → Rule/Test Engine → Draft Queue → Human Approval Gate → Tamper-Evident Audit Trail).
3. **Top Free-Tier Gaps** are closed locally (encryption at rest, free email/reset, backup script, Gemini free-tier test).
4. **Zero paid APIs** or licenses are needed (skip WhatsApp/SMS, Razorpay, Aadhaar eSign, GSTN GSP auto-filing).

---

## Phase-by-Phase Implementation Plan

### Phase 1 — Local Baseline & Demo Verification (Day 1)
**Objective:** Verify the existing v1.0 app runs smoothly on local and passes all automated checks.
- [ ] Run `python run.py --no-browser` and confirm `http://localhost:8360` and `/api/docs` load cleanly.
- [ ] Run automated test suite: `python run.py --test` (verify 35/35 tests pass).
- [ ] Walk through the core demo accounts (`Demo@12345`):
  - `owner@demo.ca360.test` (Firm Owner)
  - `audit@demo.ca360.test` (Audit Executive)
  - `manager@demo.ca360.test` (Audit Manager)
  - `partner@demo.ca360.test` (Partner)
  - `tax@demo.ca360.test` (GST Executive)
  - `client@demo.ca360.test` (Client Portal)
- [ ] Import sample CSVs from `samples/` (`gl_2025-26.csv`, `tb_2025-26.csv`, `purchase_2026-11.csv`, `gstr2b_2026-11.csv`).

**Deliverable:** Stable local demo ready for baseline walkthrough.

---

### Phase 2 — Priority Agent Pipeline (First Cut Core) (Days 2–3)
**Objective:** Showcase the top 4 high-impact agents replacing routine manual CA staff work, running on deterministic **₹0 rules**.

| # | Agent | Manual Role Replaced | Core First-Cut Output |
|---|---|---|---|
| 1 | **Audit Agent** | Junior / Article Assistant | Runs 15 automated tests on TB/GL, ranks High/Med/Low exceptions, proposes follow-up tasks |
| 2 | **GST Agent** | GST Executive | Reconciles GSTR-2B vs Purchase Register, buckets differences, proposes clear-diff tasks |
| 3 | **Document Agent** | Office Clerk / Junior | Detects SHA-256 duplicate uploads, checks missing KYC/Bank/FS categories, flags 60-day expiry |
| 4 | **Compliance Agent** | Compliance Coordinator | Tracks overdue & 30-day due filings, flags unassigned obligations, proposes Critical/High tasks |

- [ ] Verify the 7-step background pipeline on all 4 agents:
  1. Trigger / Input (upload CSV/PDF or click *Run Agent*)
  2. Permission-checked Fact Collector (numbered facts `[1]`, `[2]`, ...)
  3. Deterministic Rule & Test Engine (free, offline)
  4. Optional AI Reasoning (Gemini free tier / OFF by default)
  5. Draft & Proposed Action Queue (nothing executed yet)
  6. Human Approval Gate (Maker-Checker: preparer cannot self-approve)
  7. Executed Action + Hash-linked Activity Log
- [ ] Confirm `verify_chain()` passes on the Activity Log after approvals.

**Deliverable:** Working end-to-end human-to-agent workflow with approval gate.

---

### Phase 3 — Free (₹0) Security & Reliability Hardening (Days 4–5)
**Objective:** Close the highest-priority security gaps identified in the Gap Analysis without paid tools.
- [ ] **PAN / TAN DB Encryption:** Add `cryptography` (Fernet / AES-256) encryption-at-rest for sensitive fields in `models.py` / `deps.py`.
- [ ] **Uploaded File Encryption:** Encrypt uploaded documents in `data/` on write and decrypt on 5-minute signed download.
- [ ] **Free Email & Password Reset:** Wire Gmail SMTP (~500/day) or Brevo Free tier for invite emails and self-service token-based password reset.
- [ ] **Local Backup Script:** Add a simple scheduled script (`backup.py` / PowerShell) to back up `data/ca360.db` (or PostgreSQL dump) and `data/` folder daily.
- [ ] **PostgreSQL Readiness (Optional Local):** Test `DATABASE_URL` with local free PostgreSQL and draft RLS policy migration for `tenant_id`.

**Deliverable:** Hardened local build suitable for real internal pilot data (after CA review).

---

### Phase 4 — Optional Free LLM Test & Remaining 8 Agents (Days 6–7)
**Objective:** Verify the remaining 8 agents and test optional free-tier LLM summarization safely.
- [ ] Test **Financial Analyst**, **Risk**, **Notice**, **Client Communication**, **Research**, **Billing**, and **Workforce** agents on demo data.
- [ ] Confirm **Tax Agent** identifies missing IT/TDS documents and proposes portal upload requests.
- [ ] *(Optional)* Add a **Gemini API Free Tier** key in `.env` (`AI_PROVIDER=gemini`, `GEMINI_API_KEY=...`), enable `ai_external` in Firm Settings, and verify:
  - PAN, GSTIN, TAN, email, and phone are stripped before leaving the server.
  - Usage & token cost estimates log properly.
  - Rule-based fallback works cleanly when no key is set or rate-limited.

**Deliverable:** All 12 agents verified (rule-based default + optional Gemini free tier).

---

### Phase 5 — Manager Demo & Sign-Off (Day 8)
**Objective:** Present the local First Cut to management and gather decisions for Phase 2 / Production.
- [ ] Run a 10-minute live demo across roles (`Audit Exec` → `Audit Manager` → `Partner` → `GST Exec` → `Firm Owner` → `Client Portal`).
- [ ] Confirm decisions on:
  1. CA review & approval of starter compliance due dates and 15 audit test thresholds.
  2. Whether external AI (Gemini/Claude) is allowed for client names/amounts.
  3. Future Phase 2 budget (hosting, SSL, WhatsApp/SMS, OCR, GSP filing, payment gateway).

---

## Explicitly Out of Scope for First Cut (Paid / Deferred)
- Cloud deployment / production hosting & HTTPS setup
- Official WhatsApp Business API & DLT SMS gateways
- Live GSTN / Income Tax auto-filing (requires paid GSP license)
- Online payment gateway (Razorpay / Stripe ~2% MDR)
- Legally valid Aadhaar eSign / DSC API
- Paid Cloud OCR & direct Tally/Zoho/SAP live API sync
- Third-party penetration testing & SOC2/ISO audit
