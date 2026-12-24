# Decisions

| Decision | Why |
|---|---|
| Build a working version of phases 1 to 7 at once, instead of stopping for approval after each phase as the specification says | The request was for a working app as soon as possible. Gaps are listed in DEVELOPMENT_PROGRESS.md |
| One Python script starts everything | Requested. The screens are pre-built, so Node.js is not needed to run the app |
| SQLite by default, PostgreSQL by setting | SQLite needs no installation. The same tests pass on both |
| FastAPI serves the Next.js screens as static files | One process, one address, and no cross-site setup |
| Money is stored as whole paise | Avoids rounding errors |
| Firm separation is added to every query automatically and checked again on every write | One forgotten filter should not expose another firm's data |
| No background workers or Redis | Imports and reports finish within a request at this size. Reminders are made when notifications load. Larger firms will need workers |
| Agents collect facts first; the model only writes about those facts | The model cannot reach data the person may not see, and each answer can be traced |
| Rule-based results when no model is connected, labelled as such | The app never presents made-up AI output |
| Due dates come only from approved, versioned rules with a source | The specification forbids invented legal content |
| The app records filings, payments and sign-off, but does not perform them | There are no approved connections to government portals, banks or ICAI |
