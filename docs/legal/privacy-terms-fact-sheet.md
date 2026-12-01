# Mentible: privacy and terms fact sheet (for counsel)

**Purpose:** factual basis for drafting the Privacy Policy and Terms of Use
(issue #663). Describes what the product does as built, read from the code and
schema on `main` (2026-12-01). It is not legal advice and does not propose legal
wording. Items marked **CONFIRM** need an owner answer or a check outside the repo.
Items marked **GAP** are places where the built behaviour may not match what a
policy would promise; counsel and the owner should decide those before publishing.

**Current legal pages:** `mobile/app/legal/privacy.tsx`, `mobile/app/legal/terms.tsx`
(both DRAFT placeholders). Footer: `mobile/src/components/landing/LandingFooter.tsx`.

---

## 1. Who we are and what the product is

- **Operator / data controller:** Sivakumar Mambakkam (individual, sole decision-maker
  per ADRs). Legal entity status **CONFIRM** (no entity found in the repo).
- **Contact / support address:** **CONFIRM** (the footer comment says "by the owner
  (support address)"; the actual address is not in this repo).
- **Product:** Mentible (name pending trademark clearance). Web app at
  `https://mentible.app/` (also `mambakkam.net/app/mentible`), Android APK, read-only
  demo at `/demos/mentible`. Audience: subject-matter experts and self-learners
  (ADR-037). Users write and publish "books" (structured educational content)
  generated with AI.
- **Commercial model:** services-led (ADR-039, ADR-043). Self-serve payments deferred.
  Managed AI usage carries a metered allowance (ADR-005). **CONFIRM** whether any
  payment processing is live; no live payment processor was found in the code paths
  reviewed (RevenueCat code is dormant per project memory).

## 2. Accounts and sign-in

- Identity provider: **Supabase Auth** (external IdP, verified by JWKS; no password
  storage in our backend, ADR-014). Sign-in: email, Google. Apple is planned for iOS.
- Data we receive from the IdP token: `sub` (Supabase user id), `email`.
- Backend `account` table: `id`, `idp_sub`, `email`, `created_at`,
  `synced_library_ref`, active provider pointer.
- Guest / device-only mode exists with no account (public demo mode).
- Super-admin operators are a config allowlist (`SUPER_ADMIN_EMAILS`), not a user
  attribute. Admin actions are logged to `admin_audit` (actor email, action, target
  sub, timestamp).

## 3. AI model providers (the largest disclosure item)

- Prompts and content the user enters (topics, source text, uploaded material,
  feedback text on drafts) are sent to third-party model providers to generate
  content. Providers in code: **Anthropic**, **OpenAI**, **Groq**, **OpenRouter**,
  **Google Gemini** (`wegofwd-llm` / `pipeline/providers`).
- Two key paths:
  - **Managed (default):** we hold the provider API key; calls are billed to us and
    covered by the plan allowance (ADR-005, `managed_vault` source).
  - **BYOK (optional):** the user's own key is sent in the request body for each
    call, is never stored server-side, and is kept on the device (expo-secure-store).
- **GAP:** the code does not record which provider's terms apply to a given
  generation beyond a provenance stamp on the content. Policy must name providers and
  say whether user content is used for model training. Provider data-retention terms
  for the **managed** path were flagged as unconfirmed (`docs/proposals/2026-08-25-groq-default-testing-phase.md`).
  **CONFIRM** each provider's no-training / retention terms for API use.
- Groq is US-based (no residency review done for others). **CONFIRM** data location
  for each provider used in production.

## 4. Data we store (backend Postgres)

| Table | Personal data | Notes |
|---|---|---|
| `account` | IdP sub, email | Deleted on account deletion (see §8) |
| `device` | device id, label, platform, first/last seen | Cascades with account |
| `provider_credential` | provider id, custody source, status, last verified | No key material stored server-side for BYOK; managed key held in vault |
| `usage_event` | account id, provider, model, token counts, cost, job id | Metering. Cascades with account |
| `generation_event` | account id, route, timestamp | Cascades with account |
| `generation_job` | job state (key is in Redis only, TTL 120 s) | **CONFIRM** job-row retention |
| `analytics_event` | optional user id, anonymous id, session id, event name, device class, acquisition source, properties (jsonb) | Journey analytics (ADR-023/030 family). **GAP:** user id is set NULL on deletion, but anonymous id and session id remain. Whether these are personal data depends on counsel's view. Opt-in/consent for analytics **not found in code** |
| `journey_state` | per-project journey stage, stall reason, intervention status, customer response type | Used to decide follow-up emails (see §6) |
| `app_feedback` | **name, email**, page, payload | In-app feedback form. **GAP:** `ON DELETE SET NULL` keeps name and email after account deletion, by design ("analysis data that must outlive a deleted account"). The policy must disclose this and the basis for it, or the design must change |
| `admin_audit` | admin email, actor sub, target sub | Not cascaded; retained as an audit trail |
| `author_commons_entry` | owner sub, author name, account name, title, description, cover SVG, language, published date | Public listing. **GAP:** `owner_sub` has no foreign key and the account-deletion path (`accounts/repo.py` `delete_account`) does not delete these rows. **CONFIRM** whether listings are removed on deletion; the code reviewed does not do it |
| `project`, `project_input`, `project_membership`, `project_invitation`, `artifact`, `artifact_version`, `approval`, `topic_approval`, `topic_feedback`, `topic_version`, `shared_draft`, `published_book_owner` | Project and content records; invited reviewer emails (`project_invitation`); reviewer approvals and feedback text | Content is user-generated; reviewers are other people whose email we hold |
| `synced_book`, `synced_epub`, `synced_shelves`, `sync_keyset` | User library sync (opt-in, zero-knowledge per ADR-014 D5) | **CONFIRM** that sync is live and that encryption is as described; ADR-014 is still Proposed |

**Device-local data (not on our servers):** BYOK keys (expo-secure-store), local
library (bookStore: localStorage/IndexedDB on web, app storage on Android), reader
state. Per-origin on web (project memory: `reference_web_library_storage_and_migration`).

## 5. Content users publish

- **Author Commons (public):** a user can publish a book to a public listing: title,
  author name, account display name, description, cover art (SVG), language, formats
  (EPUB/PDF). Listings are readable by anyone without an account.
- **Shared drafts / project sharing:** owners invite reviewers by email; reviewers see
  one project only (ADR-037 `project_membership`).
- **Open Shelves (ADR-028):** the device downloads books from third-party sources
  directly; we store feed metadata only. Policy should say we do not host those files.
- Takedown / complaint process for Author Commons: **not built**. Tracked as #670
  (marked HIGH before public launch). Counsel should advise on the notice-and-takedown
  wording and the process the operator must actually run.

## 6. Communications

- Transactional email via **ZeptoMail** (welcome, project/invitation, and
  intervention emails). Templates in `backend/src/email/templates/`.
- Follow-up ("intervention") emails are sent from journey analytics state (ADR-030
  family). **CONFIRM** that they are sent only to users who opted in, or that the
  lawful basis is documented. Sends are manual-only per project memory
  (`project_intervention_email_control_2026_10_11`), which is a relevant fact for
  counsel.
- Push notifications (FCM) are part of the design (D2). **CONFIRM** whether live.

## 7. Authentication and secrets handling (what we promise technically)

- Keys and tokens are never written to logs or to database rows (ADR-001). Enforced by
  a log redaction filter and tests.
- Backend holds a Supabase service-role key only if set (opt-in). **Production: unset**
  (ADR-022 prod posture decision, 2026-06-30). So in production, account deletion
  removes the app row but **not** the Supabase sign-in identity. **GAP** if the policy
  promises that deletion removes sign-in.
- Hosting: self-managed VPS running Docker (Nginx, FastAPI, Redis, Postgres). **CONFIRM**
  physical location and provider. Not in this repo.

## 8. Deletion and retention

- **In-app "Delete account"** (`DELETE /api/v1/account`): deletes the `account` row;
  device, credential, usage and generation rows cascade. Client clears device data
  (keys, local library, onboarding) per ADR-022 D5.
- **Stated schedule:** CLAUDE.md says account deletion purges "within 30 days; library
  purged immediately on request" (ADR-014 D8). **CONFIRM** this is implemented as a
  scheduled job. No scheduler exists at MVP (CLAUDE.md backend rule 5), so the 30-day
  window may not be enforced automatically.
- **Retained after deletion (see GAP notes above):** `app_feedback` (name, email),
  `analytics_event` (anonymous id, session id), `admin_audit`, `author_commons_entry`
  (unless removed manually), any content in other users' projects where the user was a
  reviewer (`topic_feedback`, `approval` keep actor references **CONFIRM**).
- **Content retention:** no automatic expiry of user content found.
- **Data export:** not found in code. **CONFIRM** whether users can export their data
  (GDPR/UK GDPR access and portability).
- **Right to erasure of backups:** backup policy not in repo. **CONFIRM**.

## 9. Users under 18

- Adults only (CLAUDE.md). Sign-up self-attestation of age 18+ is **planned (v1.1+)**;
  **CONFIRM** whether a gate exists in the live app. Not found in the code reviewed.

## 10. Terms-relevant product behaviour

- **User content and licence:** users own their content (CLAUDE.md compliance section).
  Publishing to Author Commons grants a licence to display it: **the grant wording is
  not written anywhere in the repo** and must be drafted by counsel.
- **AI-generated content:** outputs are AI-generated with human review gates
  (ADR-034 persona validation, approvals). No accuracy guarantee is intended; the
  policy must say so and address reliance on educational content.
- **Trademark:** "Mentible" is not yet cleared; "Mentable" exists in the market
  (`docs/trademark-sweep-2026-06-30.md`). Terms should not assert trademark rights
  until clearance is done.
- **Acceptable use / moderation:** content moderation exists for the shared
  library (ADR-021, admin moderation of common projects is an open feature #569).
- **Store listings:** Google Play requires a privacy policy URL and a data-safety form
  matching this fact sheet. **CONFIRM** which store submissions are planned.
- **Governing law, liability, disputes, age, price changes:** nothing in the repo.

## 11. Open items summary

| # | Question | Owner |
|---|---|---|
| 1 | Legal entity and contact address | Owner |
| 2 | Provider no-training and retention terms (Anthropic, OpenAI, Groq, OpenRouter, Gemini), managed path especially | Counsel + owner |
| 3 | Is `app_feedback` name/email retention after deletion acceptable? | Counsel |
| 4 | `analytics_event` consent basis; are anonymous ids personal data? | Counsel |
| 5 | Author Commons: remove listings on account deletion? Takedown process (#670) | Owner + counsel |
| 6 | Author Commons licence grant wording | Counsel |
| 7 | Deletion within 30 days: scheduled job exists? Backups? | Owner |
| 8 | Data export feature? | Owner |
| 9 | Hosting location (VPS) and Supabase region | Owner |
| 10 | Intervention email lawful basis | Counsel |
| 11 | Age gate in live app | Owner |
| 12 | Whether sync, FCM, payments are live in production | Owner |

## 12. Sources in the repo

- `docs/adr/ADR-014-*` (accounts, device-local keys, deletion D8)
- `docs/adr/ADR-022-*` (identity deletion, prod posture)
- `docs/adr/ADR-005-*` (managed vs BYOK)
- `docs/adr/ADR-020-*` (super-admin, audit)
- `docs/adr/ADR-021-*`, `ADR-028-*`, `ADR-037-*` (sharing, feeds, reviewers)
- `backend/alembic/versions/0001, 0003, 0005, 0028, 0030, 0032, 0040, 0044` (schema)
- `backend/src/accounts/repo.py`, `backend/src/accounts/router.py` (deletion)
- `mobile/app/legal/*.tsx`, `mobile/src/components/landing/LandingFooter.tsx`
