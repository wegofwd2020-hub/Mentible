# Gap analysis: Mentible vs. the MindStudio "one-person business" feature list

**Source criteria:** "One-person billion-dollar business with Claude" (Luis Chavez-Mattos, 19 Sep 2026, https://www.mindstudio.ai/blog/one-person-billion-dollar-business-claude). Every feature below is labelled **article** in the origin column. The article's example product is an AI-agent QA tool, so many items do not transfer to a book platform. Those are marked Not applicable with a reason.

**Scope and method:** read-only review of `main` (backend, mobile, compiler, docs). No application code changed. Evidence is file path and line where a quick read confirmed it. "No evidence found" means a targeted search returned nothing.

**Assumption to confirm:** the prompt says the pilot ends 31 March 2027. No such date appears in the repo (`grep 2027` finds nothing relevant). "Needed for the pilot" below uses that date as given.

## Acronyms and terms

<table border="1" cellpadding="6" cellspacing="0">
<thead><tr><th>Term</th><th>Meaning</th></tr></thead>
<tbody>
<tr><td>ADR</td><td>Architecture Decision Record (files in <code>docs/adr/</code>). ADR-005, ADR-020, ADR-037, ADR-043 are cited below.</td></tr>
<tr><td>AI</td><td>Artificial Intelligence</td></tr>
<tr><td>BYOK</td><td>Bring Your Own Key: the user supplies their own LLM provider API key</td></tr>
<tr><td>CI</td><td>Continuous Integration (automated test and lint runs on each change)</td></tr>
<tr><td>CLAUDE</td><td><code>CLAUDE.md</code>, the project instruction file for Claude Code</td></tr>
<tr><td>CTA</td><td>Call To Action: a button or link that asks the visitor to act, such as "Book a 30-minute conversation" or "Become a design partner"</td></tr>
<tr><td>DOCX</td><td>Microsoft Word document format (Office Open XML)</td></tr>
<tr><td>EPUB</td><td>Electronic Publication: an ebook file format</td></tr>
<tr><td>F1–F14</td><td>Feature IDs for the 14 article criteria in this analysis (not standard acronyms)</td></tr>
<tr><td>ID</td><td>Identifier</td></tr>
<tr><td>KDP</td><td>Amazon Kindle Direct Publishing (the "KDP pack" is the upload bundle for it)</td></tr>
<tr><td>LLM</td><td>Large Language Model</td></tr>
<tr><td>PDF</td><td>Portable Document Format</td></tr>
<tr><td>POST</td><td>HTTP POST method (used for API requests that create or submit data)</td></tr>
<tr><td>QA</td><td>Quality Assurance</td></tr>
<tr><td>RLS</td><td>Row-Level Security (Postgres per-row access policies). Mentible deliberately does not use it.</td></tr>
<tr><td>SBQ-TRUST-001</td><td>Internal ticket label for the Content Trust Manifest work</td></tr>
<tr><td>SME</td><td>Subject-Matter Expert</td></tr>
<tr><td>STATUS</td><td><code>docs/STATUS.md</code>, the canonical record of what is built</td></tr>
<tr><td>UI</td><td>User Interface</td></tr>
</tbody></table>


---

## Step 1: Feature map

Origin for every row: **article**.

<table border="1" cellpadding="6" cellspacing="0">
<thead><tr><th>ID</th><th>Feature (article)</th><th>Applicable?</th><th>Status</th><th>Evidence</th><th>Gap severity</th><th>Needed for pilot (31 Mar 2027)?</th><th>Suggested next step</th></tr></thead>
<tbody>
<tr><td>F1</td><td>Idea validation: would specific people pay; does software alone deliver it; can one person sell and support it</td><td>Yes (business item)</td><td>Partial</td><td>Customer-discovery material exists but no completed results: <code>docs/research/physician-deck-interview-script.md</code> (5–8 interviews planned), <code>docs/research/student-deck-panel-review.md</code> (LLM pre-filter, scored 3/10 and 4/10). No recorded interview outcomes found.</td><td>Medium</td><td>No</td><td>Run the interview script with real users and record results in <code>docs/research/</code>. This is a business item, so missing code is not a gap.</td></tr>
<tr><td>F2</td><td>Intake: prospect submits a form; system evaluates fit and recommends next step; founder decides</td><td>Yes (founder pipeline, not a product feature)</td><td>Partial</td><td>In-app CTA opens an external Calendly link (<code>mobile/app/work-with-me.tsx:9-11</code>) or a <code>mailto:</code> (<code>:29</code>). No intake form, fit logic, or backend intake route found (search of <code>backend/src</code> for intake/lead/prospect returns only unrelated hits).</td><td>Medium</td><td>Yes</td><td>A manual path (Calendly + email) already covers the pilot. If a form is wanted, add a short form that emails the founder. Keep fit judgement manual.</td></tr>
<tr><td>F3</td><td>Support: routine questions answered from a product guide; money or account requests drafted and routed to founder</td><td>Yes</td><td>Partial</td><td>In-app Help search over local topics (<code>mobile/app/(tabs)/help.tsx</code>, <code>mobile/src/help-content/topics.ts</code>). Support contact is <code>mailto:</code> (<code>mobile/app/(tabs)/help.tsx:190</code>). No drafting or routing logic.</td><td>Low</td><td>No</td><td>Make the routing rule explicit in the Help copy (money and account questions go to the founder). Automated drafting is not needed at pilot scale.</td></tr>
<tr><td>F4</td><td>Approval gates: system never sends contracts, charges cards, or makes commitments on its own</td><td>Yes</td><td>Built. Server gate live; residual gaps listed in F4 status below</td><td><em>Original finding, before PRs #698–#707:</em> approval record is append-only and enforced in the approve/withdraw endpoints (<code>backend/src/trust/router.py:1801-1890</code>; topic-level at <code>:1893+</code>). But the <strong>publish and export paths do not check approval on the server</strong>: <code>backend/src/export/router.py:79-110</code> (no approval check); <code>backend/src/library/router.py:61-140</code> (Author Commons publish, no approval check); derivatives accept a flat <code>source_text</code> with no approval check (<code>backend/src/derivatives/router.py:146-185</code>; topic-version path checks project access only, not <code>is_validated</code>). The UI gates publish on <code>is_validated</code> (<code>mobile/app/trust/[projectId].tsx:1331-1333</code>) and that is the only gate.</td><td>Low (was Blocker; residual gaps only)</td><td>Yes</td><td>Server-side: require a <code>validated</code> approval for any trust-sourced publish (<code>/library/{id}/publish</code>, export of a trust project) and for topic-version derivatives. Flat-text derivative drafting can stay, but its output must not auto-publish. Add tests that call the endpoints directly, not through the UI.</td></tr>
<tr><td>F5</td><td>Core workflow: runs a fixed, repeatable set of scenarios against the subject; scores results; flags failures</td><td>Partial (Mentible does not run scenarios against a subject)</td><td>Partial</td><td>Deterministic coverage and readability per version (<code>backend/src/trust/quality.py:1-15</code>). Sentence-level LLM grounding per section (<code>backend/src/trust/grounding.py:1-10</code>). Compile validation and visual goldens for PDF (<code>compiler/__tests__/</code>, pdf-layout-verify skill).</td><td>Medium</td><td>No</td><td>Acceptable as-is for a book platform. If a fixed "scenario" set is wanted, use a fixed set of drafting prompts with the grounding check as the scorer.</td></tr>
<tr><td>F6</td><td>Failure diagnosis: failed cases passed to model for root-cause analysis and suggested fix</td><td>Partial (grounding flags failures, no diagnosis)</td><td>Partial</td><td>Grounding returns <code>supported / partial / unsupported</code> per claim with cited sources (<code>backend/src/trust/grounding.py</code>, <code>_Claim</code>). No root-cause or suggested-fix field. A repair loop exists for schema conformance only (<code>backend/src/trust/generate.py</code>).</td><td>Low</td><td>No</td><td>Optional: add a "suggest rewrite" action on <code>unsupported</code> claims that reuses the existing generate loop.</td></tr>
<tr><td>F7</td><td>Run history: stores results over time; report shows what changed between runs and what remains unresolved</td><td>Yes</td><td>Partial</td><td>Immutable versions (<code>backend/src/trust/models.py</code>). Compare screen (<code>mobile/app/trust/compare/[versionId].tsx</code>). Grounding reports stored per version (<code>grounding_repo</code>, <code>trust/router.py:558-563</code>). No "unresolved" view across versions.</td><td>Low</td><td>No</td><td>Show open <code>unsupported</code> claims across the last two versions on the compare screen.</td></tr>
<tr><td>F8</td><td>Client-facing report: document that proves what was tested, shown to the customer</td><td>Yes</td><td>Partial</td><td>Approval record exists with <code>recorded_via</code> provenance (<code>trust/router.py:552-577</code>). Export attaches a compliance and integrity manifest (<code>backend/src/export/trust.py:108-222</code>), but <strong>the manifest carries no approval or sign-off block</strong> (no approval reference in <code>export/trust.py</code>). The landing copy says readers "can see who stood behind the content"; this is not in the exported artifact.</td><td>High</td><td>Yes</td><td>Add an approval block (approver, <code>recorded_via</code>, <code>approved_at</code>, version hash) to the exported manifest, or a sign-off page in the PDF.</td></tr>
<tr><td>F9</td><td>Privacy: customer's private content stays in that customer's own workspace</td><td>Yes</td><td>Built</td><td>Project access is one guard: owner, or invited reviewer via membership (<code>backend/src/trust/access.py:19-25</code>). Tests: <code>backend/tests/test_trust_access.py</code>, <code>backend/tests/test_trust_role_matrix.py</code>. Library is per account (<code>backend/src/library/router.py</code>, <code>principal.sub</code>). Author Commons is public by design (<code>docs/STATUS.md:79-80</code>). Isolation is app-level, not RLS (ADR-037 nuance). The privacy policy is still a draft (<code>docs/legal/privacy-terms-fact-sheet.md</code>, issue #663).</td><td>Medium</td><td>Yes</td><td>Keep the test suite green. Confirm the privacy draft states the app-level model accurately and that Commons is public.</td></tr>
<tr><td>F10</td><td>Lead generation: find prospects from public sources, explain fit, draft outreach; founder approves each message</td><td><strong>Not applicable</strong> (product). Go-to-market activity, not product code.</td><td>Missing (no code; no evidence found)</td><td>No evidence found in code. Outreach is a founder task.</td><td>None (product)</td><td>Founder-side: Yes (outreach still needed for the pilot)</td><td>Keep outreach manual. Do not build prospecting into the product.</td></tr>
<tr><td>F11</td><td>Repeatable offer: little customisation per customer, self-serve onboarding</td><td>Yes</td><td>Partial</td><td>Services-led sprint is the offer (ADR-037, ADR-043). Self-serve paid launch is superseded (ADR-043, Accepted 2026-10-24). Billing code exists but is not the launch path (<code>backend/src/billing/plans.py</code>, <code>pricing.py</code>). Guest mode and first-run wizard exist (<code>mobile/src/onboarding/FirstRunWizard.tsx</code>). <strong>The sprint is not self-serve.</strong></td><td>Low</td><td>No (sprint is delivered by hand)</td><td>State plainly that the sprint is not self-serve. Self-serve onboarding is the Phase 2 question.</td></tr>
<tr><td>F12</td><td>Non-determinism handling: larger repeatable test set because one pass or fail is not reliable</td><td>Yes</td><td>Missing</td><td>No repeated-run evaluation for drafting quality. Trust and grounding tests use mocked LLMs (<code>backend/tests/test_trust_grounding.py</code>, <code>test_trust_grounding_task.py</code>), which is required by CLAUDE.md ("never hit a live Anthropic in CI"). No fixture-based eval harness found.</td><td>Medium</td><td>No</td><td>Add an offline eval: a fixed set of recorded source-to-draft cases, run N times against a live provider locally (not CI), with pass rates recorded.</td></tr>
<tr><td>F13</td><td>Focused positioning: narrow customer segment rather than a general category</td><td>Yes (business item)</td><td>Partial</td><td>ADR-037 sets SME-primary, self-learner secondary. Landing copy names "authors, educators, and publishers" (<code>mobile/src/components/landing/Hero.tsx</code>). Broad on the landing page.</td><td>Low</td><td>No</td><td>Pick one segment for the pilot and use it in the landing copy.</td></tr>
<tr><td>F14</td><td>Early milestone: a handful of paying customers who give feedback</td><td>Yes (business item)</td><td>Partial</td><td>Feedback from named testers exists (<code>docs/feedback/book_feedback_01.md</code>, <code>docs/feedback/book_feedback_01_analysis.md</code>). Author Commons is live (<code>docs/STATUS.md:79-80</code>). No evidence of paying customers in the repo.</td><td>None (business item)</td><td>n/a</td><td>Track paying design partners outside the repo.</td></tr>
</tbody></table>


### Applicability summary (Step 1)

- **Yes:** F1, F2, F3, F4, F7, F8, F9, F11, F12, F13, F14 (11)
- **Partial applicability:** F5, F6 (2). Grounding maps to these, but the article's "scenario suite" and "root cause" framing only partly fits a book platform.
- **Not applicable:** F10 (1). Prospecting is go-to-market work the founder does, not a product feature.

---

## Step 2: Site claims verified

Claims are taken from `mobile/src/components/landing/Hero.tsx`, `Phases.tsx`, and `PilotCTA.tsx`.

<table border="1" cellpadding="6" cellspacing="0">
<thead><tr><th>Claim</th><th>Verdict</th><th>Evidence and notes</th></tr></thead>
<tbody>
<tr><td>Eleven output formats from one approved source (book, EPUB, PDF, DOCX, KDP pack, LinkedIn post, carousel, X thread, image card, animated card, audio)</td><td><strong>Partial</strong></td><td>The formats exist: EPUB, PDF, DOCX, and pack (<code>backend/src/export/router.py:45-60</code>); LinkedIn and X (<code>derivatives/router.py</code> <code>/post</code>, platform <code>linkedin</code>/<code>x</code> in <code>derivatives/schemas.py:15</code>); carousel (<code>/carousel</code>); image card (<code>/card</code>); animated card (<code>/animated</code>); audio (<code>/audio</code>). "Book" is the in-app book, not a separate export. <strong>"From one approved source" is not enforced</strong>: derivatives accept flat <code>source_text</code> with no approval check (<code>derivatives/router.py:146-185</code>).</td></tr>
<tr><td>Grounding check that flags unsupported sentences</td><td><strong>Verified</strong> (with caveat)</td><td>Sentence-level <code>supported / partial / unsupported</code> per section (<code>backend/src/trust/grounding.py</code>). Runs on demand: <code>POST /api/v1/trust/artifacts/versions/{version_id}/grounding-check</code> (<code>trust/router.py:691-706</code>). It is not automatic and does not block publish.</td></tr>
<tr><td>Expert or reviewer sign-off with withdrawal</td><td><strong>Verified</strong></td><td>Approve and withdraw are append-only (<code>trust/router.py:1801-1890</code>); topic-level equivalents at <code>:1893+</code>. Withdraw returns 409 if not currently approved. Provenance via <code>recorded_via</code>.</td></tr>
<tr><td>Nothing publishes without sign-off</td><td><strong>Verified</strong> (server gate live; residual gaps, see F4 status)</td><td>The Publish button was gated on <code>is_validated</code> in the UI only before PR #698; the server now gates trust-project export and publish (<code>mobile/app/trust/[projectId].tsx:1331-1333</code>). Server gates now cover trust-project export and publish (<code>export/router.py</code>, <code>library/router.py</code>; PR #698, #703). Residual gaps (see F4 status) do not let a publish skip approval, so the copy can stand.</td></tr>
<tr><td>Source library that sorts transcripts, notes, and links</td><td><strong>Partial</strong></td><td>Source kinds <code>transcript</code>, <code>note</code>, <code>link</code> exist (<code>trust/schemas.py</code>, <code>trustClient.ts</code>). The user picks the kind. No automatic sorting or labelling found.</td></tr>
<tr><td>Author Commons, a shared library of finished books</td><td><strong>Verified</strong></td><td>List and detail endpoints (<code>backend/src/library/commons_router.py:77-122</code>); takedown and report flow (<code>commons_router.py:182+</code>, <code>library/commons_takedown.py</code>); status in <code>docs/STATUS.md:79-80</code>.</td></tr>
</tbody></table>


### Claim verdict counts (Step 2)

- **Verified:** 3 (grounding, sign-off with withdrawal, Author Commons)
- **Partial:** 2 (formats, source library)
- **Not found:** 0
- **Contradicted:** 1 (nothing publishes without sign-off)

---

## Step 3: Summary

### F4 status (2026-12-07)

**Status: Built.** The approval gate is live on mentible.app for trust-project export, Author Commons publish, and topic-version derivatives. Withdrawing approval unpublishes the project's listings. Residual gaps are listed below.

Work done:

- **PR #698** (`d2c327ee`): server gate on `/export`, `/export/jobs`, `/library/{id}/publish`, and topic-version derivatives. Rule: the latest version of every content topic must have an approve as its latest approval. Covers owned and member projects. An explicit `project_id` fails closed (403 / 409). Tests: `backend/tests/test_trust_publish_gate.py`.
- **PR #703**: trust-project exports now send the access token. Before this, the gate returned 401 `sign in` for every trust export.
- **PR #700, #701, #702** (client guards, not approval): Rights holder required before export or publish; alert shows the reason; placeholder reads `[not optional]`.
- **PR #704** (`25f5667b`): compile-time approval re-check (a withdrawal during an async compile stores and publishes nothing); server-side whole-book assembly from approved versions (`assemble=true`); 413 cap on the assembled book.
- **PR #707** (`e02a06c6`, merged 2026-12-07): withdrawing a version or topic-version approval unpublishes the project's live Commons listings and drops their artifacts (migration `0047`, `author_commons_entry.project_id`). Deleting a project hides its listings. Withdraw and unpublish run in one transaction. Anonymous `/export` and `/export/jobs` return 401 (cover exempt). Derivatives may not import library or export publish paths (test).
- **Deploy** (2026-12-07): backend `e02a06c6`, pin PR #708, migration `0047` applied, readyz 200. Web `mentible.app` built from `main@50f5a061`.
- **Tests:** backend CI passed on PR #707 (run with a Postgres service, so DB-backed tests ran). Mobile: 2228 tests pass.

Residual gaps:

- **Artifact-path single-draft export** still takes client-supplied content. It is gated by whole-project approval, but its content is not assembled on the server.
- **Client-supplied `project_id`** on publish. The link is not derived from topic overlap on the server. The publish gate still requires approval for the project named, so the risk is a wrong link, not a bypass.
- **Legacy Commons listings** published before migration `0047` have no project link and are not unpublished on withdrawal.
- **Old Android builds** do not send the access token, so their exports return 401 until a new APK ships.
- **Signed-out users** get a generic export error, not a sign-in prompt.

Decisions: withdrawal policy is unpublish (option B, project link stored). Anonymous export is gated.

Optional follow-ups (none blocks F4): derive the project link on the server; backfill legacy listings; server-assemble artifact-path exports; ship a new APK.

### Pilot blockers

Applicable, needed for the pilot, status Partial or Missing:

1. **F4 Approval gates (Low, built).** Server gate and F4 fixes live on mentible.app (PRs #698, #704, #707, #708). Residual gaps are listed in F4 status.
2. **F8 Client-facing report (High).** The exported artifact carries no sign-off record. The pilot sells "an expert-approval record" (`PilotCTA.tsx`), so this needs to exist in the output.
3. **F2 Intake (Medium).** Works manually today (Calendly and email). Needed for the pilot but not a code blocker.
4. **F9 Privacy (Medium).** Isolation is built and tested. The privacy policy is still a draft (#663), so the pilot cannot go out on it yet.

### Overclaims

- "Nothing publishes without sign-off": **Verified.** The server gates trust-project export, Author Commons publish, and topic-version derivatives on approval. Residual gaps (see F4 status) do not bypass approval.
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
6. **Publish gate:** resolved. Author Commons publish requires approval for trust-sourced books, and withdrawing approval unpublishes the listing (PR #707).

---

## Counts

### By status (14 features)

<table border="1" cellpadding="6" cellspacing="0">
<thead><tr><th>Status</th><th>Count</th><th>IDs</th></tr></thead>
<tbody>
<tr><td>Built</td><td>2</td><td>F4, F9</td></tr>
<tr><td>Partial</td><td>10</td><td>F1, F2, F3, F5, F6, F7, F8, F11, F13, F14</td></tr>
<tr><td>Missing</td><td>2</td><td>F10 (not applicable as product), F12</td></tr>
<tr><td>Unclear</td><td>0</td><td></td></tr>
</tbody></table>


### By gap severity (14 features)

<table border="1" cellpadding="6" cellspacing="0">
<thead><tr><th>Severity</th><th>Count</th><th>IDs</th></tr></thead>
<tbody>
<tr><td>Blocker</td><td>0</td><td>None</td></tr>
<tr><td>High</td><td>1</td><td>F8</td></tr>
<tr><td>Medium</td><td>5</td><td>F1, F2, F5, F9, F12</td></tr>
<tr><td>Low</td><td>6</td><td>F3, F4, F6, F7, F11, F13</td></tr>
<tr><td>None</td><td>2</td><td>F10 (product not applicable), F14 (business item)</td></tr>
</tbody></table>


### By applicability (14 features)

<table border="1" cellpadding="6" cellspacing="0">
<thead><tr><th>Applicability</th><th>Count</th><th>IDs</th></tr></thead>
<tbody>
<tr><td>Yes</td><td>11</td><td>F1, F2, F3, F4, F7, F8, F9, F11, F12, F13, F14</td></tr>
<tr><td>Partial</td><td>2</td><td>F5, F6</td></tr>
<tr><td>Not applicable</td><td>1</td><td>F10</td></tr>
</tbody></table>


### Needed for the pilot (of 14)

- Yes: 4 (F2, F4, F8, F9)
- No: 10
