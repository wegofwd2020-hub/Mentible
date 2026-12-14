import {
  collectMathHtml,
  rasterizeMath,
  replaceMathWithImages,
} from "../src/mathRaster";
import type { Book, LessonOutput } from "../src/types";

jest.mock("../src/rasterize", () => ({
  rasterizeManyToPngResilient: jest.fn(async (svgs: string[]) => svgs.map((_, i) => Buffer.from(`png-${i}`))),
}));

const KATEX_INLINE =
  '<span class="katex"><math xmlns="http://www.w3.org/1998/Math/MathML"><semantics><mrow><mi>v</mi></mrow>' +
  '<annotation encoding="application/x-tex">v=d/t</annotation></semantics></math></span>';
const KATEX_BLOCK =
  '<span class="katex"><math xmlns="http://www.w3.org/1998/Math/MathML" display="block"><semantics><mrow><mi>E</mi></mrow>' +
  '<annotation encoding="application/x-tex">E=mc^2</annotation></semantics></math></span>';

function lessonWithMath(...bodies: string[]): LessonOutput {
  return {
    topic: "Math",
    level: "intro",
    language: "en",
    synopsis: "Has math.",
    learning_objectives: ["See math"],
    sections: bodies.map((b, i) => ({ heading: `S${i}`, body_markdown: b })),
    key_takeaways: ["Math helps"],
    further_reading: [],
  };
}
function bookWithLesson(lesson: LessonOutput): Book {
  return {
    id: "33333333-3333-3333-3333-333333333333",
    title: "Math Book",
    toc: { subjects: [{ subject_label: "S", units: [{ id: "u1", title: "T", subtopics: [], prerequisites: [] }] }] },
    createdAt: "2026-08-17T00:00:00.000Z",
    updatedAt: "2026-08-17T00:00:00.000Z",
    content: { u1: { topicId: "u1", title: "T", lesson, generatedAt: "2026-08-17T00:00:00.000Z" } },
  };
}

describe("collectMathHtml", () => {
  it("extracts every rendered KaTeX MathML span, in order", () => {
    const html = `<p>before</p>${KATEX_INLINE}<p>mid</p>${KATEX_BLOCK}`;
    const lesson = lessonWithMath(html);
    const found = collectMathHtml(bookWithLesson(lesson));
    expect(found).toHaveLength(2);
    expect(found[0]).toContain("v=d/t");
    expect(found[1]).toContain("E=mc^2");
  });
});

describe("rasterizeMath", () => {
  it("batches unique MathML fragments and returns a data-URI PNG per fragment", async () => {
    const map = await rasterizeMath([KATEX_INLINE, KATEX_INLINE, KATEX_BLOCK]);
    expect(map.size).toBe(2); // deduped
    expect(map.get(KATEX_INLINE)).toMatch(/^data:image\/png;base64,/);
  });

  it("returns an empty map without rasterizing when there is no math", async () => {
    const { rasterizeManyToPngResilient } = require("../src/rasterize");
    (rasterizeManyToPngResilient as jest.Mock).mockClear();
    const map = await rasterizeMath([]);
    expect(map.size).toBe(0);
    expect(rasterizeManyToPngResilient).not.toHaveBeenCalled();
  });

  it("omits a fragment from the map (never rejects) when the resilient rasterizer reports it null — the real trigger for replaceMathWithImages' MathML fallback", async () => {
    const { rasterizeManyToPngResilient } = require("../src/rasterize");
    (rasterizeManyToPngResilient as jest.Mock).mockImplementationOnce(async (svgs: string[]) =>
      svgs.map((_, i) => (i === 1 ? null : Buffer.from(`png-${i}`))),
    );
    const map = await rasterizeMath([KATEX_INLINE, KATEX_BLOCK]);
    expect(map.size).toBe(1);
    expect(map.has(KATEX_INLINE)).toBe(true);
    expect(map.has(KATEX_BLOCK)).toBe(false); // this one "failed to rasterize"
  });

  it("warns on stderr with the dropped count when fewer fragments rasterize than requested", async () => {
    const { rasterizeManyToPngResilient } = require("../src/rasterize");
    (rasterizeManyToPngResilient as jest.Mock).mockImplementationOnce(async (svgs: string[]) =>
      svgs.map((_, i) => (i === 1 ? null : Buffer.from(`png-${i}`))),
    );
    const errorSpy = jest.spyOn(console, "error").mockImplementation(() => {});
    await rasterizeMath([KATEX_INLINE, KATEX_BLOCK]);
    expect(errorSpy).toHaveBeenCalledTimes(1);
    expect(errorSpy).toHaveBeenCalledWith(expect.stringContaining("1 of 2 equations could not be rasterized"));
    errorSpy.mockRestore();
  });

  it("does not warn when every fragment rasterizes successfully", async () => {
    const errorSpy = jest.spyOn(console, "error").mockImplementation(() => {});
    await rasterizeMath([KATEX_INLINE, KATEX_BLOCK]);
    expect(errorSpy).not.toHaveBeenCalled();
    errorSpy.mockRestore();
  });

  it("labels the raster-miss warning by profile — epub2 says LaTeX text, not the kdp default", async () => {
    const { rasterizeManyToPngResilient } = require("../src/rasterize");
    (rasterizeManyToPngResilient as jest.Mock).mockImplementationOnce(async (svgs: string[]) =>
      svgs.map((_, i) => (i === 1 ? null : Buffer.from(`png-${i}`))),
    );
    const errorSpy = jest.spyOn(console, "error").mockImplementation(() => {});
    await rasterizeMath([KATEX_INLINE, KATEX_BLOCK], "epub2");
    expect(errorSpy).toHaveBeenCalledWith(expect.stringContaining("[epub2]"));
    expect(errorSpy).toHaveBeenCalledWith(expect.stringContaining("LaTeX text"));
    expect(errorSpy).not.toHaveBeenCalledWith(expect.stringContaining("Kindle"));
    errorSpy.mockRestore();
  });
});

describe("replaceMathWithImages", () => {
  it("replaces a matched fragment with an <img> carrying the LaTeX as alt, tagged inline vs block", () => {
    const pngByMathml = new Map([
      [KATEX_INLINE, "data:image/png;base64,AAA="],
      [KATEX_BLOCK, "data:image/png;base64,BBB="],
    ]);
    const out = replaceMathWithImages(`<p>${KATEX_INLINE}</p><p>${KATEX_BLOCK}</p>`, pngByMathml);
    expect(out).toContain('<img class="math math-inline" alt="v=d/t" src="data:image/png;base64,AAA="/>');
    expect(out).toContain('<img class="math math-block" alt="E=mc^2" src="data:image/png;base64,BBB="/>');
    expect(out).not.toContain("<math");
  });

  it("leaves a fragment unchanged (never breaks the compile) on a raster miss", () => {
    const out = replaceMathWithImages(`<p>${KATEX_INLINE}</p>`, new Map());
    expect(out).toContain("<math");
    expect(out).not.toContain("<img");
  });

  it("kdp map-miss keeps MathML (unchanged — EPUB3 tolerates it)", () => {
    const out = replaceMathWithImages(`<p>${KATEX_INLINE}</p>`, new Map(), "kdp");
    expect(out).toContain("<math");
    expect(out).not.toContain("<img");
  });

  it("epub2 map-miss degrades to XHTML-1.1-valid LaTeX text, never MathML (which is invalid in XHTML 1.1)", () => {
    const out = replaceMathWithImages(`<p>${KATEX_INLINE}</p><p>${KATEX_BLOCK}</p>`, new Map(), "epub2");
    expect(out).not.toContain("<math"); // MathML would fail epubcheck as EPUB2
    expect(out).not.toContain("<img"); // no raster available
    expect(out).toContain('<span class="math math-inline math-fallback">v=d/t</span>');
    expect(out).toContain('<span class="math math-block math-fallback">E=mc^2</span>');
  });

  it("epub2 still uses the <img> when the raster IS present (fallback only on miss)", () => {
    const pngByMathml = new Map([[KATEX_INLINE, "data:image/png;base64,AAA="]]);
    const out = replaceMathWithImages(`<p>${KATEX_INLINE}</p>`, pngByMathml, "epub2");
    expect(out).toContain('<img class="math math-inline" alt="v=d/t" src="data:image/png;base64,AAA="/>');
    expect(out).not.toContain("math-fallback");
  });

  it("end-to-end: one fragment failing to rasterize stays MathML while the rest become <img>", async () => {
    const { rasterizeManyToPngResilient } = require("../src/rasterize");
    (rasterizeManyToPngResilient as jest.Mock).mockImplementationOnce(async (svgs: string[]) =>
      svgs.map((svg: string) => (svg === KATEX_BLOCK ? null : Buffer.from("ok"))),
    );
    const pngByMathml = await rasterizeMath([KATEX_INLINE, KATEX_BLOCK]);
    const out = replaceMathWithImages(`<p>${KATEX_INLINE}</p><p>${KATEX_BLOCK}</p>`, pngByMathml);
    expect(out).toMatch(/<img class="math math-inline" alt="v=d\/t"/); // rasterized
    expect(out).toContain(KATEX_BLOCK); // failed fragment — untouched MathML
  });
});

// The fixtures above are hand-written KaTeX output. This runs real book
// markdown through renderMarkdown (and its sanitiser), which must keep KaTeX's
// <annotation> — it is the only source of the alt text and the epub2 fallback.
describe("math from real book markdown", () => {
  const book = bookWithLesson(lessonWithMath("Speed is $v=d/t$ here."));

  it("keeps the LaTeX for the <img> alt text", async () => {
    const found = collectMathHtml(book);
    expect(found).toHaveLength(1);
    const out = replaceMathWithImages(`<p>${found[0]}</p>`, await rasterizeMath(found), "kdp");
    expect(out).toMatch(/<img class="math math-inline" alt="v=d\/t" src="data:image\/png;base64,/);
  });

  it("keeps the LaTeX for the epub2 raster-miss fallback", () => {
    const found = collectMathHtml(book);
    const out = replaceMathWithImages(`<p>${found[0]}</p>`, new Map(), "epub2");
    expect(out).toContain('<span class="math math-inline math-fallback">v=d/t</span>');
  });
});
