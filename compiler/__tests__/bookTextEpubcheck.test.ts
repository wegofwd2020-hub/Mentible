// Two ways the book-HTML sanitiser in markdown.ts made a default-profile EPUB
// fail epubcheck:
//  - a no-break space (in prose, a typed `&nbsp;`, or KaTeX MathML for
//    `\text{10 km}` / `\ ` / `~`) came out as the HTML entity `&nbsp;`, which
//    XML does not define: FATAL RSC-016 (the chapter is not well-formed XML);
//  - every formula lost KaTeX's <semantics>/<annotation>, leaving the TeX source
//    as bare text inside <math>: ERROR RSC-005, once per equation.
// The well-formedness check in epub.test.ts uses fast-xml-parser, which flags
// neither (unknown entities pass, and it has no MathML schema), so this
// compiles such a book and runs the real epubcheck on it.
//
// Needs Java (to run epubcheck.jar) — auto-skips locally without it, mirroring
// kdpEpubcheck.test.ts's `gated` pattern. Default profile only: no
// rasterization, so no Puppeteer/Chromium.

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { compileEpub } from "../src/epub";
import type { Book, LessonOutput } from "../src/types";

function javaAvailable(): boolean {
  try {
    execFileSync("java", ["-version"], { stdio: "ignore" });
    return true;
  } catch {
    return false;
  }
}

const EPUBCHECK_JAR = require("epubcheck-assets") as string;
const gated = javaAvailable() ? describe : describe.skip;

const LESSON: LessonOutput = {
  topic: "Book Text Fixture",
  level: "intro",
  language: "en",
  synopsis: "A tiny fixture book with no-break spaces and maths for the epubcheck gate.",
  learning_objectives: ["Understand the gate"],
  sections: [
    { heading: "Prose", body_markdown: "A run of 10\u00a0km, or 5&nbsp;km typed as an entity." },
    { heading: "Maths", body_markdown: "The distance is $d = 10\\ \\text{km}$, written $a~b$ or $\\text{10 km}$." },
  ],
  key_takeaways: ["It validates"],
  further_reading: [],
};

function fixtureBook(): Book {
  return {
    id: "66666666-6666-6666-6666-666666666666",
    title: "Book Text Epubcheck Fixture",
    toc: { subjects: [{ subject_label: "S", units: [{ id: "u1", title: "T1", subtopics: [], prerequisites: [] }] }] },
    createdAt: "2026-12-12T00:00:00.000Z",
    updatedAt: "2026-12-12T00:00:00.000Z",
    metadata: { author: "Fixture Author", status: "release" },
    content: { u1: { topicId: "u1", title: "T1", lesson: LESSON, generatedAt: "2026-12-12T00:00:00.000Z" } },
  };
}

gated("EPUB with maths and no-break spaces — epubcheck gate", () => {
  it("passes epubcheck with zero fatals/errors (no &nbsp; entity, no bare TeX in <math>)", async () => {
    const bytes = await compileEpub(fixtureBook());
    const tmp = path.join(os.tmpdir(), `book-text-epubcheck-${Date.now()}.epub`);
    fs.writeFileSync(tmp, bytes);
    let output = "";
    try {
      output = execFileSync("java", ["-jar", EPUBCHECK_JAR, tmp], { encoding: "utf8" });
    } catch (err) {
      // epubcheck exits non-zero on errors; stdout/stderr still carries the report.
      const e = err as { stdout?: string; message: string };
      output = e.stdout ?? e.message;
    } finally {
      fs.unlinkSync(tmp);
    }
    expect(output).toMatch(/0 fatals \/ 0 errors \//);
  }, 60_000);
});
