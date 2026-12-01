# Author Commons: takedown and complaint process (spec)

**Issue:** #670 (HIGH, blocks public launch) · **Depends on:** #671 (decided: self-approval,
takedown after) · **Related:** ADR-021 D5, D8 · `docs/superpowers/specs/2026-11-24-author-commons-design.md` §7, §8.1

**Status:** DRAFT for owner and counsel review. Items marked **[OWNER]** need a decision.
Items marked **[COUNSEL]** need legal wording. Nothing here is legal advice.

---

## 1. Problem

Books go live the moment an author publishes (#671). Any signed-in member can read
them. The only removal today is the owner's own **Hide** (`POST /api/v1/library/{book_id}/hide`,
owner-only). Nothing lets a third party report a listing or lets the operator remove one.
Public launch needs a route for complaints (copyright, defamation, harmful or unlawful
content, impersonation) and a way to act on them.

## 2. Goal

A documented path that lets anyone report a listing, lets the operator hide it quickly,
and lets the operator decide whether it comes back or is removed. Every step is audited.

**Done when** (from #670):
- the path exists: intake, who acts, response time, how a book is hidden for all members;
- it is linked from the Commons page;
- the operator actions are in `admin_audit`.

## 3. Lifecycle

Mirrors ADR-021 D3, adapted to the current `status` seam (`live` | `hidden` today):

| State | Visible to members | Set by | Reversible |
|---|---|---|---|
| `live` | yes | author publish | — |
| `hidden` (owner) | no | owner Hide | yes (owner republish) |
| `flagged` (new) | no | operator, on a report | yes (restore → `live`) |
| `removed` (new) | no | operator, after review | no (terminal for the public copy) |

- A **flagged** book is hidden from all members at once. Its files and project are kept,
  so a restore is quick.
- A **removed** book is hidden from all members and cannot be republished by the author
  without operator action. The author's private copy is not affected (ADR-021 D3).
- **[OWNER]** Should `removed` also delete the stored EPUB/PDF files, or keep them for a
  retention period? Default in this spec: keep them 30 days, then purge (matches the
  account deletion window in ADR-014 D8). Confirm the period.

Schema: add `flagged` and `removed` to the `status` CHECK on `author_commons_entry`
(migration), and add `flag_reason` and `flagged_at` columns. Repo and router need the
matching states. Republish must refuse `flagged` and `removed` for the owner.

## 4. Intake

- **Channel 1 (in app):** a **Report** action on each Commons listing and on the listing
  page. It opens a short form: reason (choose one: copyright, defamation or harassment,
  harmful or illegal content, impersonation, other), a free-text description, and an
  optional contact email for follow-up. Submissions go to a new `commons_report` table.
  The reporter must be signed in (abuse control).
- **Channel 2 (email):** a published support address for reports that cannot use the app
  (rights holders, non-users). **[OWNER]** Which address? It must exist and be monitored
  before launch. Email reports are entered into `commons_report` by the operator.
- **Linked from:** the Commons page footer, and a "Report or takedown" link in the
  listing. **[COUNSEL]** Final wording of the notice and the required elements for a
  copyright notice.

A report never shows the reporter's identity to the author. The author may be told the
reason category and the outcome.

## 5. Triage and action

1. Report arrives → the book is **not** hidden by a single report. For a category that is
   clearly serious (proposed: harmful or illegal content and impersonation), the book is
   **flagged** once **3 (owner-confirmed, `commons_auto_flag_min_reporters`)** different
   accounts have reported it. Each account counts once, however many reports it files.
   Other reports wait for triage. Setting the threshold to 1 restores hide-on-first-report.
2. **Triage** (operator, super-admin, ADR-020). Acknowledge the reporter within
   **[OWNER: 2 business days, proposed]**.
3. Operator chooses:
   - **Flag** (hide now, review further). Author is notified with the reason category.
   - **Dismiss** (no action). Reporter is told the outcome.
   - **Remove** (after review). Author is notified; the book is removed.
4. **Author response.** The author may reply with a counter-notice or explanation
   (**[COUNSEL]** whether a counter-notice process is needed and its timing). A
   restore after a counter-notice is an operator decision.
5. **Repeat offenders:** **[OWNER]** threshold for suspending the account (proposed:
   two upheld removals → suspend, via the existing admin suspend in ADR-020).

**Response targets** (proposed; **[OWNER]** confirm):
- acknowledge: 2 business days
- decision on a flagged book: 5 business days
- removal from the public listing after an upheld complaint: same day as the decision

## 6. Operator tooling

- **Admin API** (`/api/v1/admin/commons/...`, `require_super_admin`):
  - `GET /reports` (open reports, newest first)
  - `POST /reports/{id}/triage` (dismiss, flag, remove)
  - `POST /entries/{book_id}/restore` (flagged → live)
- Each action writes `admin_audit` with actor, action, target (book id and report id), and
  a reason. The same as ADR-020 D5.
- Admin console: a reports list under the admin tab. Metadata only. The operator does not
  get a copy of the book from the console; the public listing already exposes what
  members can read.

## 7. Notifications

- **Author:** email on flag and on removal, with the reason category and how to respond.
  Sent through ZeptoMail (existing). **[COUNSEL]** notice wording.
- **Reporter:** email on outcome, if a contact email was given.
- No notification reveals the reporter's identity or account.

## 8. Privacy and records

- `commons_report` stores: reporter account id (nullable if email-only), reason,
  description, contact email (if given), status, timestamps. Retention **[COUNSEL]**
  (proposed: keep for the duration of any dispute, then delete after 2 years).
- Reports are not deleted when a reporter deletes their account; the reporter reference is
  nulled (same pattern as `app_feedback`).
- Feeds into the privacy fact sheet (`docs/legal/privacy-terms-fact-sheet.md` §4, §5).

## 9. Not in scope

- Automated moderation (the AI-assisted triage in ADR-021 D5 is future work; this spec is
  operator-only).
- Appeals beyond the author response in §5.4.
- Takedown of books hosted outside Mentible (Open Shelves, ADR-028): the device downloads
  those directly; we store metadata only.

## 10. Build plan (after sign-off)

1. Migration: `status` values, `flag_reason`, `flagged_at`, `commons_report` table.
2. Repo and router: report intake, owner republish guard for flagged or removed books.
3. Admin API and audit, per §6.
4. Mobile: Report action and form on the listing, footer link, and author notice view.
5. Email templates (author flag/remove, reporter outcome).
6. Tests: state machine (every transition, including illegal ones), audit row per action,
   republish refused for flagged or removed, reporter identity not returned to author.
7. Help content: `FEATURES` entry and Help topic (Definition of Done in CLAUDE.md).

## 11. Open decisions

| # | Decision | Owner |
|---|---|---|
| 1 | Support address for reports | OWNER |
| 2 | Which report categories auto-hide: harmful or illegal, impersonation (distinct-reporter threshold: 3, confirmed) | ~~OWNER~~ decided |
| 3 | Acknowledge and decision response targets | OWNER |
| 4 | Retention of files after removal (30 days proposed) | OWNER |
| 5 | Repeat-offender threshold | OWNER |
| 6 | Notice wording, copyright elements, counter-notice process | COUNSEL |
| 7 | Report retention period | COUNSEL |
