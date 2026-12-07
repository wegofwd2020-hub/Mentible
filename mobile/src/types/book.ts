// Book-authoring types — mirror the backend StructuredTOC shape
// (pipeline/toc_structurer.py) and the POST /structure request/response.

import type { LessonOutput, Provenance } from "@/types/lesson";
import type { GenerationParams } from "@/types/generationParams";
import type { TrustManifest } from "@/types/trust";

// A subtopic is either a bare label (legacy books / structurer output) or a
// { label, detail } pair. `label` is a short 3–5 word heading shown in the
// authoring outline and folded into the generation topic; `detail` is the long
// descriptive scope text — fed to generation as guidance. Keeping the union
// means every book ever saved still loads unchanged; use the helpers below
// instead of branching on the type inline.
export type Subtopic = string | { label: string; detail?: string };

export function subtopicLabel(s: Subtopic): string {
  return typeof s === "string" ? s : s.label;
}

export function subtopicDetail(s: Subtopic): string | undefined {
  return typeof s === "string" ? undefined : s.detail;
}

export interface TopicNode {
  // Client-assigned stable id (kept across edits/reorders so generated content
  // can be keyed to a topic). Not part of the backend StructuredTOC contract —
  // /structure neither sends nor returns it. Optional for back-compat with
  // books saved before generate-all existed; backfilled on load.
  id?: string;
  title: string;
  subtopics: Subtopic[];
  prerequisites: string[];
  // Free-text author guidance re-applied on every (re)generation of this topic
  // (e.g. "add a diagram for the T-shape"). Persisted so refinements stick.
  enhancementInstructions?: string;
  // Trust-project input source ids this topic draws from (read-only coverage
  // display — Slice B Structure/TOC). Client-only, like `id`: not part of the
  // backend StructuredTOC contract. Absent on Studio-authored books.
  source_ids?: string[];
}

export interface SubjectNode {
  subject_label: string;
  units: TopicNode[];
}

export interface StructuredTOC {
  subjects: SubjectNode[];
}

export interface StructureRequest {
  request_id: string;
  raw_toc: string;
  grade?: number;
  api_key: string;
  model?: string;
}

export interface StructureResponse {
  job_id: string;
  status: "queued";
}

// The /structure job result polled from the shared /jobs/{id} endpoint.
export type StructureJobStatus = "queued" | "running" | "done" | "failed";

export interface StructureJobResponse {
  job_id: string;
  status: StructureJobStatus;
  result?: StructuredTOC;
  error?: string;
}

// Extra content types beyond the lesson. These mirror exactly the shapes
// emitted by the OnDemand book-export contract (StudyBuddy_OnDemand
// `backend/src/admin/book_export.py`), so a migrated book.json drops straight in.
// Field names are snake_case to match the vendored pipeline schema (like
// LessonOutput). They are optional on GeneratedTopic: native single-lesson
// generation produces only `lesson`; a migrated book may carry all five.

export interface TutorialSection {
  section_id: string;
  title: string;
  content: string; // markdown
  examples: string[]; // markdown each
  practice_question: string;
}

export interface TutorialOutput {
  title: string;
  sections: TutorialSection[];
  common_mistakes: string[];
}

export interface QuizOption {
  option_id: string; // "A" | "B" | "C" | "D"
  text: string;
}

export interface QuizQuestion {
  question_id: string;
  question_text: string; // markdown (may contain GFM tables / KaTeX)
  question_type: string; // "multiple_choice"
  options: QuizOption[];
  correct_option: string; // "A" | "B" | "C" | "D"
  explanation: string; // markdown
  difficulty: string; // "easy" | "medium" | "hard"
}

export interface QuizSet {
  set_number: number | null;
  questions: QuizQuestion[];
  total_questions: number | null;
  passing_score: number | null;
  estimated_duration_minutes: number | null;
}

export interface ExperimentStep {
  step_number: number | null;
  instruction: string;
  expected_observation: string;
}

export interface ExperimentQuestion {
  question: string;
  answer: string;
}

export interface ExperimentOutput {
  experiment_title: string;
  materials: string[];
  safety_notes: string[];
  steps: ExperimentStep[];
  questions: ExperimentQuestion[];
  conclusion_prompt: string;
}

// One chapter of an imported book (Open Shelves F1).
//
// DELIBERATELY separate from `GeneratedTopic`/`content`: that type means
// LLM-generated, schema-validated material with provenance and a trust manifest.
// An imported chapter is third-party prose we unzipped. Reusing `content` would
// be the tempting shortcut and it would lie to the type system.
export interface ImportedChapter {
  chapterId: string; // == the TOC unit id
  title: string;
  /** The chapter's body HTML, RAW and untouched. UNSANITIZED and it may still
   *  contain remote references — the render boundary owns both sanitization
   *  and reference-dropping (spec D-I4/D-I6). Import has no DOM to do it with
   *  (Hermes) — five rounds of regex rewriting at import proved unsafe. */
  html: string;
  /** This chapter's in-zip images: zip path → data: URI (see `chapterImageMap`,
   *  `@/openshelves/epubImages`). The render boundary walks the real parsed
   *  DOM and swaps each `<img src>` for its entry here, dropping every
   *  remaining non-`data:` reference. Refs-in-schema, exactly like topic
   *  figures (media slice 1). */
  images: Record<string, string>;
  importedAt: string; // ISO
}

// An image file attached by the author to a topic (media feature slice 1).
// Ref only: bytes live on device at `media/<bookId>/<id>.<ext>` (see mediaStore);
// they are never stored in this JSON. Rendered in a Figures block and inflated
// into the compile payload as a data: URI.
export interface TopicImage {
  id: string; // randomUUID (@/lib/uuid)
  file: string; // device-relative, e.g. "media/<bookId>/<id>.jpg"
  mime: string; // one of MIME_ALLOWLIST
  caption?: string; // plain-text caption — VISIBLE text, shown under the figure
  // Alt text: what a reader who cannot see the image gets instead. A different
  // job from the caption, for a different reader — "Fig 1. The Krebs cycle" is a
  // good caption and a useless alt. Optional; `figureAltText()` resolves the
  // fallback (@/lib/figuresHtml) and is the ONLY place alt is decided.
  alt?: string;
  width?: number;
  height?: number;
  addedAt: string; // ISO
}

// An audio narration clip attached to a topic (ADR-040 rung 2). Ref only:
// bytes live on device at `media/<bookId>/<id>.mp3` (see mediaStore); they are
// never stored in this JSON. Mirrors TopicImage exactly. `title`/`transcript`
// come free from the P4 narration engine (generate_narration's {title,script})
// when the clip was produced by generateAndStoreTopicAudio — both optional so
// a hand-attached clip (future authoring path) can omit them.
export interface TopicAudio {
  id: string; // randomUUID (@/lib/uuid)
  file: string; // device-relative, e.g. "media/<bookId>/<id>.mp3"
  mime: string; // "audio/mpeg" (the only format the P4 TTS engine produces today)
  title?: string; // narration title, from generate_narration
  transcript?: string; // the narration script — a11y + search; cheap, the engine already returns it
  durationMs?: number; // optional, if cheaply known
}

// One topic's generated content, produced by the generate-all loop (lesson
// only) or imported from a migrated book (lesson + any of the extras).
export interface GeneratedTopic {
  topicId: string;
  title: string; // snapshot of the topic title at generation time
  lesson: LessonOutput;
  tutorial?: TutorialOutput;
  quizSets?: QuizSet[];
  experiment?: ExperimentOutput;
  generatedAt: string;
  // Which provider/model + versions produced this content (when known). Absent
  // on pre-Phase-3c units and on imported books.
  provenance?: Provenance;
  // Content Trust Manifest (ADR-015) persisted by the backend once SBQ-TRUST-001's
  // worker wiring lands. Until then it's absent and the badge is built from
  // `provenance` + `generatedAt` (ADR-016 D7 — no new generation data required).
  trust?: TrustManifest;
  // Monotonic regeneration count for this unit (ADR-016 D7 content version).
  // Bumped by setTopicContent on every overwrite; absent/0 = original generation.
  revisionCount?: number;
  // Author-attached images for this topic (ordered = render order). Refs only.
  images?: TopicImage[];
  // Narration audio clips for this topic (ADR-040 rung 2). Ordered; refs only.
  audio?: TopicAudio[];
}

// Conventional bibliographic metadata → EPUB OPF (dc:*) + colophon page on
// compile. All optional; kept aligned with compiler/src/types.ts BookMetadata.
export interface BookMetadata {
  author?: string;
  authorFileAs?: string;
  publisher?: string;
  language?: string; // dc:language + package xml:lang (default "en")
  description?: string;
  // Inline vector cover for the in-app shelf (BookCover). Kept React-Native-SVG
  // safe (inline attributes only — no <style>/CSS/gradients) so it renders on
  // native as well as web. Distinct from the compiler's EPUB/PDF cover.
  coverSvg?: string;
  // Full-bleed cover artwork as a data: URI (JPEG/PNG/WebP, ~1600px wide, EXIF
  // stripped). The compiler draws the cover over it. Max ~5 MB before resize.
  coverImage?: string;
  // Small copy of coverImage (~360px JPEG) for the "Your books" shelf.
  coverThumb?: string;
  subjects?: string[];
  // Free-form author tags for in-app organisation + future search (ADR-027 D7).
  // App-only: distinct from `subjects`/dc:subject and NOT yet emitted to EPUB
  // (compiler/src/types.ts intentionally not synced for this field yet).
  tags?: string[];
  // Publication format label for a trust-published asset (e.g. "Long-form essay").
  // App-only, shown in the Library book-metadata window. Distinct from the book
  // TITLE (which is the project/work name) — the format was previously (wrongly)
  // used as the title.
  format?: string;
  rights?: string;
  date?: string;
  identifier?: string; // ISBN/UUID; defaults to book id
  series?: string;
  seriesIndex?: number;
  accessibility?: BookAccessibility; // EPUB Accessibility 1.1 (schema.org a11y) metadata

  // Release lifecycle (ADR-008). Absent or "release" → no watermark. These drive
  // the cover's edition stamp (editionLabel) and the colophon — kept aligned with
  // compiler/src/types.ts BookMetadata.
  status?: "draft" | "release"; // "draft" watermarks the artifact
  version?: string; // e.g. "1.0"
  edition?: string; // e.g. "First Edition"
  releaseDate?: string; // ISO date, set on release
  watermark?: string; // explicit override text; else "DRAFT" when status === "draft"
  revisionHistory?: { version: string; date: string; notes?: string }[];

  // Editorial review (surfaced in the Library book-metadata window). Distinct
  // from the trust manifest's `review.human_approved` gate — this is the named
  // human reviewer of record. Populated by the review workflow (not built yet)
  // or hand-set in the bundled default-library manifest. Absent ⇒ "Not reviewed".
  reviewedBy?: string; // reviewer name/identity
  reviewedOn?: string; // ISO date the review was completed
}

// EPUB Accessibility 1.1 metadata (schema.org a11y vocabulary). Auto-derived
// from content on compile; these fields override/extend. Kept aligned with
// compiler/src/types.ts BookAccessibility. We do not auto-claim WCAG conformance
// or alt text — conformsTo/certifiedBy are for audited titles. See
// docs/PROFESSIONAL_PUBLISHING.md.
export interface BookAccessibility {
  summary?: string; // schema:accessibilitySummary
  accessModes?: string[]; // schema:accessMode (replaces auto set)
  accessModeSufficient?: string[]; // schema:accessModeSufficient (each entry a comma-joined set)
  features?: string[]; // schema:accessibilityFeature (merged with auto)
  hazards?: string[]; // schema:accessibilityHazard (default ["none"])
  conformsTo?: string; // dcterms:conformsTo URL — only when conformant
  certifiedBy?: string; // a11y:certifiedBy
}

// Provenance of a stored book. "bundled" = seeded read-only from the default
// shareable library (ADR-017); absent/"user" = authored or imported by the user;
// "imported" = unzipped from a third-party EPUB (Open Shelves F1) — carries
// `chapters`, never `content`. Editing a bundled book forks a user-owned copy
// (copy-on-write, ADR-017 D3), and bundled books are excluded from the D18
// fair-use cap once that cap exists.
export type BookSource = "bundled" | "user" | "imported";

// A book persisted on the device (local-first, per ADR-003 D1).
export interface Book {
  id: string;
  title: string;
  toc: StructuredTOC;
  createdAt: string;
  updatedAt: string;
  // Set when this book was assembled from a trust project (ADR-037). Sent to the
  // server as `project_id` so the approval gate (F4) can enforce sign-off. Never
  // part of the book payload itself.
  trustProjectId?: string;
  // Where this book came from. Absent ⇒ user-authored/imported (treated as
  // "user"). "bundled" marks a seeded default-library book (ADR-017).
  source?: BookSource;
  // Per-topic generated content, keyed by TopicNode.id. Absent until the user
  // runs "generate all". Orphaned entries (topic removed) are pruned on save.
  content?: Record<string, GeneratedTopic>;
  // Imported book chapters, keyed by TOC unit id (Open Shelves F1). Only on
  // `source: "imported"` books; never mixed with `content`.
  chapters?: Record<string, ImportedChapter>;
  // Source-grounded quizzes generated from an imported chapter (Open Shelves
  // F2), keyed by the same chapter/TOC unit id as `chapters`. A DELIBERATE
  // companion, not a merge into `chapters[id]`: generating a quiz must never
  // touch `chapters[id].html` (the F1 read-only invariant — the chapter is
  // third-party prose we unzipped, not something we rewrite).
  chapterQuizzes?: Record<string, QuizSet>;
  // The book's generation template (level / depth / pages …) — the single
  // source of truth for generating any topic in this book. Seeded from the
  // global default (settingsStore) at creation; defaulted on load if missing.
  generationParams?: GenerationParams;
  // Bibliographic metadata for the compiled artifact (author, publisher, …).
  metadata?: BookMetadata;
}

// Lightweight index entry for the books list (no full TOC).
export interface BookMeta {
  id: string;
  title: string;
  subjectCount: number;
  unitCount: number;
  updatedAt: string;
  // Number of topics with generated content (for the books-list progress
  // readout). Absent on books saved before this field existed.
  generatedCount?: number;
  // Mirrors Book.source so the books list can badge/guard bundled books
  // without loading each full book (ADR-017).
  source?: BookSource;
  // Inline vector cover (BookMetadata.coverSvg), surfaced in the index so the
  // shelf can render a real cover without loading each full book.
  coverSvg?: string;
  // Small cover thumbnail (BookMetadata.coverThumb), surfaced in the index.
  coverThumb?: string;
}
