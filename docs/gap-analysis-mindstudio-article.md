# Gap analysis: Mentible vs. the MindStudio "one-person business" feature list

**Source criteria:** "One-person billion-dollar business with Claude" (Luis Chavez-Mattos, 19 Sep 2026, https://www.mindstudio.ai/blog/one-person-billion-dollar-business-claude). Every feature below is labelled **article** in the origin column. The article's example product is an AI-agent QA tool, so many items do not transfer to a book platform. Those are marked Not applicable with a reason.

**Scope and method:** read-only review of `main` (backend, mobile, compiler, docs). No application code changed. Evidence is file path and line where a quick read confirmed it. "No evidence found" means a targeted search returned nothing.

**Assumption to confirm:** the prompt says the pilot ends 31 March 2027. No such date appears in the repo (`grep 2027` finds nothing relevant). "Needed for the pilot" below uses that date as given.

## Acronyms and terms

| Term | Meaning |
|---|---|
| ADR | Architecture Decision Record (files in `docs/adr/`). ADR-005, ADR-020, ADR-037, ADR-043 are cited below. |
| AI | Artificial Intelligence |
| BYOK | Bring Your Own Key: the user supplies their own LLM provider API key |
| CI | Continuous Integration (automated test and lint runs on each change) |
| CLAUDE | `CLAUDE.md`, the project instruction file for Claude Code |
| CTA | Call To Action: a button or link that asks the visitor to act, such as "Book a 30-minute conversation" or "Become a design partner" |
| DOCX | Microsoft Word document format (Office Open XML) |
| EPUB | Electronic Publication: an ebook file format |
| F1–F14 | Feature IDs for the 14 article criteria in this analysis (not standard acronyms) |
| ID | Identifier |
| KDP | Amazon Kindle Direct Publishing (the "KDP pack" is the upload bundle for it) |
| LLM | Large Language Model |
| PDF | Portable Document Format |
| POST | HTTP POST method (used for API requests that create or submit data) |
| QA | Quality Assurance |
| RLS | Row-Level Security (Postgres per-row access policies). Mentible deliberately does not use it. |
| SBQ-TRUST-001 | Internal ticket label for the Content Trust Manifest work |
| SME | Subject-Matter Expert |
| STATUS | `docs/STATUS.md`, the canonical record of what is built |
| UI | User Interface |

---

## Step 1: Feature map

Origin for every row: **article**.

| ID | Feature (article) | Applicable? | Status | Evidence | Gap severity | Needed for pilot (31 Mar 2027)? | Suggested next step |
|---|---|---|---|---|---|---|---|
| F1 | Idea validation: would specific people pay; does software alone deliver it; can one person sell and support it | Yes (business item) | Partial | Customer-discovery material exists but no completed results: `docs/research/physician-deck-interview-script.md` (5–8 interviews planned), `docs/research/student-deck-panel-review.md` (LLM pre-filter, scored 3/10 and 4/10). No recorded interview outcomes found. | Medium | No | Run the interview script with real users and record results in `docs/research/`. This is a business item, so missing code is not a gap. |
| F2 | Intake: prospect submits a form; system evaluates fit and recommends next step; founder decides | Yes (founder pipeline, not a product feature) | Partial | In-app CTA opens an external Calendly link (`mobile/app/work-with-me.tsx:9-11`) or a `mailto:` (`:29`). No intake form, fit logic, or backend intake route found (search of `backend/src` for intake/lead/prospect returns only unrelated hits). | Medium | Yes | A manual path (Calendly + email) already covers the pilot. If a form is wanted, add a short form that emails the founder. Keep fit judgement manual. |
| F3 | Support: routine questions answered from a product guide; money or account requests drafted and routed to founder | Yes | Partial | In-app Help search over local topics (`mobile/app/(tabs)/help.tsx`, `mobile/src/help-content/topics.ts`). Support contact is `mailto:` (`mobile/app/(tabs)/help.tsx:190`). No drafting or routing logic. | Low | No | Make the routing rule explicit in the Help copy (money and account questions go to the founder). Automated drafting is not needed at pilot scale. |
| F4 | Approval gates: system never sends contracts, charges cards, or makes commitments on its own | Yes | Partial, server gate missing (see below) | Approval record is append-only and enforced in the approve/withdraw endpoints (`backend/src/trust/router.py:1801-1890`; topic-level at `:1893+`). But the **publish and export paths do not check approval on the server**: `backend/src/export/router.py:79-110` (no approval check); `backend/src/library/router.py:61-140` (Author Commons publish, no approval check); derivatives accept a flat `source_text` with no approval check (`backend/src/derivatives/router.py:146-185`; topic-version path checks project access only, not `is_validated`). The UI gates publish on `is_validated` (`mobile/app/trust/[projectId].tsx:1331-1333`) and that is the only gate. | **Blocker** | Yes | Server-side: require a `validated` approval for any trust-sourced publish (`/library/{id}/publish`, export of a trust project) and for topic-version derivatives. Flat-text derivative drafting can stay, but its output must not auto-publish. Add tests that call the endpoints directly, not through the UI. |
| F5 | Core workflow: runs a fixed, repeatable set of scenarios against the subject; scores results; flags failures | Partial (Mentible does not run scenarios against a subject) | Partial | Deterministic coverage and readability per version (`backend/src/trust/quality.py:1-15`). Sentence-level LLM grounding per section (`backend/src/trust/grounding.py:1-10`). Compile validation and visual goldens for PDF (`compiler/__tests__/`, pdf-layout-verify skill). | Medium | No | Acceptable as-is for a book platform. If a fixed "scenario" set is wanted, use a fixed set of drafting prompts with the grounding check as the scorer. |
| F6 | Failure diagnosis: failed cases passed to model for root-cause analysis and suggested fix | Partial (grounding flags failures, no diagnosis) | Partial | Grounding returns `supported / partial / unsupported` per claim with cited sources (`backend/src/trust/grounding.py`, `_Claim`). No root-cause or suggested-fix field. A repair loop exists for schema conformance only (`backend/src/trust/generate.py`). | Low | No | Optional: add a "suggest rewrite" action on `unsupported` claims that reuses the existing generate loop. |
| F7 | Run history: stores results over time; report shows what changed between runs and what remains unresolved | Yes | Partial | Immutable versions (`backend/src/trust/models.py`). Compare screen (`mobile/app/trust/compare/[versionId].tsx`). Grounding reports stored per version (`grounding_repo`, `trust/router.py:558-563`). No "unresolved" view across versions. | Low | No | Show open `unsupported` claims across the last two versions on the compare screen. |
| F8 | Client-facing report: document that proves what was tested, shown to the customer | Yes | Partial | Approval record exists with `recorded_via` provenance (`trust/router.py:552-577`). Export attaches a compliance and integrity manifest (`backend/src/export/trust.py:108-222`), but **the manifest carries no approval or sign-off block** (no approval reference in `export/trust.py`). The landing copy says readers "can see who stood behind the content"; this is not in the exported artifact. | High | Yes | Add an approval block (approver, `recorded_via`, `approved_at`, version hash) to the exported manifest, or a sign-off page in the PDF. |
| F9 | Privacy: customer's private content stays in that customer's own workspace | Yes | Built | Project access is one guard: owner, or invited reviewer via membership (`backend/src/trust/access.py:19-25`). Tests: `backend/tests/test_trust_access.py`, `backend/tests/test_trust_role_matrix.py`. Library is per account (`backend/src/library/router.py`, `principal.sub`). Author Commons is public by design (`docs/STATUS.md:79-80`). Isolation is app-level, not RLS (ADR-037 nuance). The privacy policy is still a draft (`docs/legal/privacy-terms-fact-sheet.md`, issue #663). | Medium | Yes | Keep the test suite green. Confirm the privacy draft states the app-level model accurately and that Commons is public. |
| F10 | Lead generation: find prospects from public sources, explain fit, draft outreach; founder approves each message | **Not applicable** (product). Go-to-market activity, not product code. | Missing (no code; no evidence found) | No evidence found in code. Outreach is a founder task. | None (product) | Founder-side: Yes (outreach still needed for the pilot) | Keep outreach manual. Do not build prospecting into the product. |
| F11 | Repeatable offer: little customisation per customer, self-serve onboarding | Yes | Partial | Services-led sprint is the offer (ADR-037, ADR-043). Self-serve paid launch is superseded (ADR-043, Accepted 2026-10-24). Billing code exists but is not the launch path (`backend/src/billing/plans.py`, `pricing.py`). Guest mode and first-run wizard exist (`mobile/src/onboarding/FirstRunWizard.tsx`). **The sprint is not self-serve.** | Low | No (sprint is delivered by hand) | State plainly that the sprint is not self-serve. Self-serve onboarding is the Phase 2 question. |
| F12 | Non-determinism handling: larger repeatable test set because one pass or fail is not reliable | Yes | Missing | No repeated-run evaluation for drafting quality. Trust and grounding tests use mocked LLMs (`backend/tests/test_trust_grounding.py`, `test_trust_grounding_task.py`), which is required by CLAUDE.md ("never hit a live Anthropic in CI"). No fixture-based eval harness found. | Medium | No | Add an offline eval: a fixed set of recorded source-to-draft cases, run N times against a live provider locally (not CI), with pass rates recorded. |
| F13 | Focused positioning: narrow customer segment rather than a general category | Yes (business item) | Partial | ADR-037 sets SME-primary, self-learner secondary. Landing copy names "authors, educators, and publishers" (`mobile/src/components/landing/Hero.tsx`). Broad on the landing page. | Low | No | Pick one segment for the pilot and use it in the landing copy. |
| F14 | Early milestone: a handful of paying customers who give feedback | Yes (business item) | Partial | Feedback from named testers exists (`docs/feedback/book_feedback_01.md`, `docs/feedback/book_feedback_01_analysis.md`). Author Commons is live (`docs/STATUS.md:79-80`). No evidence of paying customers in the repo. | None (business item) | n/a | Track paying design partners outside the repo. |

### Applicability summary (Step 1)

- **Yes:** F1, F2, F3, F4, F7, F8, F9, F11, F12, F13, F14 (11)
- **Partial applicability:** F5, F6 (2). Grounding maps to these, but the article's "scenario suite" and "root cause" framing only partly fits a book platform.
- **Not applicable:** F10 (1). Prospecting is go-to-market work the founder does, not a product feature.

---

## Step 2: Site claims verified

Claims are taken from `mobile/src/components/landing/Hero.tsx`, `Phases.tsx`, and `PilotCTA.tsx`.

| Claim | Verdict | Evidence and notes |
|---|---|---|
| Eleven output formats from one approved source (book, EPUB, PDF, DOCX, KDP pack, LinkedIn post, carousel, X thread, image card, animated card, audio) | **Partial** | The formats exist: EPUB, PDF, DOCX, and pack (`backend/src/export/router.py:45-60`); LinkedIn and X (`derivatives/router.py` `/post`, platform `linkedin`/`x` in `derivatives/schemas.py:15`); carousel (`/carousel`); image card (`/card`); animated card (`/animated`); audio (`/audio`). "Book" is the in-app book, not a separate export. **"From one approved source" is not enforced**: derivatives accept flat `source_text` with no approval check (`derivatives/router.py:146-185`). |
| Grounding check that flags unsupported sentences | **Verified** (with caveat) | Sentence-level `supported / partial / unsupported` per section (`backend/src/trust/grounding.py`). Runs on demand: `POST /api/v1/trust/artifacts/versions/{version_id}/grounding-check` (`trust/router.py:691-706`). It is not automatic and does not block publish. |
| Expert or reviewer sign-off with withdrawal | **Verified** | Approve and withdraw are append-only (`trust/router.py:1801-1890`); topic-level equivalents at `:1893+`. Withdraw returns 409 if not currently approved. Provenance via `recorded_via`. |
| Nothing publishes without sign-off | **Contradicted** (server-side) | The Publish button is gated on `is_validated` in the UI only (`mobile/app/trust/[projectId].tsx:1331-1333`). Server endpoints that publish or export do not check approval: `export/router.py:79-110`, `library/router.py:61-140`. The copy is stronger than the code. Fix the code (F4) or soften the copy until it is fixed. |
| Source library that sorts transcripts, notes, and links | **Partial** | Source kinds `transcript`, `note`, `link` exist (`trust/schemas.py`, `trustClient.ts`). The user picks the kind. No automatic sorting or labelling found. |
| Author Commons, a shared library of finished books | **Verified** | List and detail endpoints (`backend/src/library/commons_router.py:77-122`); takedown and report flow (`commons_router.py:182+`, `library/commons_takedown.py`); status in `docs/STATUS.md:79-80`. |

### Claim verdict counts (Step 2)

- **Verified:** 3 (grounding, sign-off with withdrawal, Author Commons)
- **Partial:** 2 (formats, source library)
- **Not found:** 0
- **Contradicted:** 1 (nothing publishes without sign-off)

---

## Step 3: Summary

### Pilot blockers

Applicable, needed for the pilot, status Partial or Missing:

1. **F4 Approval gates (Blocker).** Publish and export endpoints do not check approval on the server. Fix before any design partner is told that nothing publishes without sign-off.
2. **F8 Client-facing report (High).** The exported artifact carries no sign-off record. The pilot sells "an expert-approval record" (`PilotCTA.tsx`), so this needs to exist in the output.
3. **F2 Intake (Medium).** Works manually today (Calendly and email). Needed for the pilot but not a code blocker.
4. **F9 Privacy (Medium).** Isolation is built and tested. The privacy policy is still a draft (#663), so the pilot cannot go out on it yet.

### Overclaims

- "Nothing publishes without sign-off": **Contradicted** on the server path. Either fix F4 or change the copy in `Hero.tsx` and `Phases.tsx`.
- "Eleven formats from one approved source": **Partial**. Formats exist; approval is not enforced on derivatives.
- "A grounding check flags any sentence the sources do not support": **Verified**, but it is on demand and not a gate. Copy should say so.
- "A sign-off on record, so readers can see who stood behind the content": **Not found** in the exported artifact (see F8).
- "Source library sorts … into labelled sources": **Partial**. The user labels; nothing sorts automatically.

### Not applicable

- **F10 Lead generation (product):** prospecting from public sources is founder go-to-market work, not a book-platform feature. Outreach remains manual.
- Article's "agent QA scenario suite" and "root-cause diagnosis" (F5, F6) only partly apply. Grounding and compile validation fill the role for books.

### Mentible capabilities the article does not mention

- Author Commons (shared library with takedown and reporting).
- Content Trust Manifest (SBQ-TRUST-001/002) with compliance and integrity blocks.
- Originality check (`backend/src/trust/originality.py`).
- Rights attestation before export (`trust/router.py:1165`).
- Super-admin console and audit trail (ADR-020).
- Multi-provider model support with a managed-key vault and BYOK (ADR-005).
- EPUB accessibility and KDP-clean export profiles, validated with epubcheck (`compiler/__tests__/kdpEpubcheck.test.ts`).
- Source capture for transcripts and audio (`backend/src/capture/`).

### Questions for the founder

1. **Pricing model:** pilot pricing per sprint, or per book? ADR-043 defers self-serve payments, so what is the pilot price?
2. **Sprint self-serve:** is the sprint delivered by hand? If yes, the landing copy should say so (F11).
3. **Legal status:** privacy policy and terms are drafts (`docs/legal/privacy-terms-fact-sheet.md`, issue #663). Who signs off, and when?
4. **Trademark:** "Mentible" vs "Mentable" is unresolved (`docs/trademark-sweep-2026-06-30.md`, `docs/trademark-knockout-brief.md`). Is clearance a pilot gate?
5. **Pilot end date:** the prompt gives 31 March 2027. Confirm the date. It is not in the repo.
6. **Publish gate:** should Author Commons publish require a validated approval for trust-sourced books? (Needed to resolve F4.)

---

## Counts

### By status (14 features)

| Status | Count | IDs |
|---|---|---|
| Built | 1 | F9 |
| Partial | 11 | F1, F2, F3, F4, F5, F6, F7, F8, F11, F13, F14 |
| Missing | 2 | F10 (not applicable as product), F12 |
| Unclear | 0 | |

### By gap severity (14 features)

| Severity | Count | IDs |
|---|---|---|
| Blocker | 1 | F4 |
| High | 1 | F8 |
| Medium | 5 | F1, F2, F5, F9, F12 |
| Low | 5 | F3, F6, F7, F11, F13 |
| None | 2 | F10 (product not applicable), F14 (business item) |

### By applicability (14 features)

| Applicability | Count | IDs |
|---|---|---|
| Yes | 11 | F1, F2, F3, F4, F7, F8, F9, F11, F12, F13, F14 |
| Partial | 2 | F5, F6 |
| Not applicable | 1 | F10 |

### Needed for the pilot (of 14)

- Yes: 4 (F2, F4, F8, F9)
- No: 10
