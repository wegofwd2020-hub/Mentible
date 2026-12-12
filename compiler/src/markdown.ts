import { Marked, type Tokens } from "marked";
import markedKatex from "marked-katex-extension";
import { randomUUID } from "node:crypto";
import DOMPurify from "dompurify";
import { JSDOM } from "jsdom";
import type { DiagramRenderer } from "./diagrams";
import { escapeHtml } from "./html";

// A single, module-scope DOMPurify instance backed by a throwaway jsdom
// window. The compiler is server-side Node with no browser DOM, so DOMPurify
// (which needs `window`) must be given one explicitly — unlike the mobile web
// reader (mobile/src/reader/sanitize.ts), which runs in a real browser.
// Constructing the jsdom window is the expensive part; reuse it across every
// renderMarkdown() call instead of paying that cost per ```svg block.
const purify = DOMPurify(new JSDOM("").window);

// Book text is untrusted: marked passes raw HTML through verbatim, and the
// renderer then fetches whatever URL it finds. Every URL-bearing attribute is
// therefore checked here. Only inline data: images, audio and video may load; an <a href> may
// keep a plain http(s) link (a link is clicked, never fetched). Everything else
// is removed, so nothing reachable from book text can make the renderer or a
// reader fetch another address.
const URL_ATTRS = new Set([
  "src", "href", "xlink:href", "poster", "background", "data", "action", "formaction",
  "srcset", "codebase", "cite", "longdesc", "usemap", "manifest", "icon", "lowsrc", "dynsrc",
]);
// Undo CSS comments and escapes before looking for url(), so forms such as
// u\72l( or u/**/rl( cannot hide a fetch from the check below.
function cssDecoded(value: string): string {
  return value
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/\\([0-9a-f]{1,6})\s?/gi, (_m, hex: string) => {
      // Out-of-range or surrogate code points would make fromCodePoint throw.
      const cp = parseInt(hex, 16);
      return String.fromCodePoint(cp === 0 || cp > 0x10ffff || (cp >= 0xd800 && cp <= 0xdfff) ? 0xfffd : cp);
    })
    .replace(/\\([\s\S])/g, "$1");
}

const LOCAL_CSS_URL = /^\s*url\(\s*["']?#[^)"']*["']?\s*\)\s*$/i;
purify.addHook("uponSanitizeAttribute", (node, data) => {
  try {
    const raw = data.attrValue ?? "";
    // CSS url() can fetch too (SVG paint and filter attributes, style text), so
    // any url() that is not a local #fragment is removed from every attribute.
    // The raw and the decoded value must both pass; a mismatch drops the attribute.
    const decoded = cssDecoded(raw);
    // Whitespace and backslashes removed, comments removed: catches u r l ( forms.
    const squashed = raw.replace(/\/\*[\s\S]*?\*\//g, "").replace(/[\s\\]/g, "");
    const mentionsUrl = (v: string) => /url\s*\(/i.test(v);
    // Any escape next to a parenthesis is refused outright: no legitimate SVG
    // paint, filter or style value needs one.
    const escapedCall = raw.includes("\\") && raw.includes("(");
    const localOnly = LOCAL_CSS_URL.test(raw) && LOCAL_CSS_URL.test(decoded);
    if (escapedCall || (!localOnly && (/url\(/i.test(squashed) || mentionsUrl(raw) || mentionsUrl(decoded)))) {
      data.keepAttr = false;
      return;
    }
  } catch {
    data.keepAttr = false; // fail closed: anything that cannot be checked is removed
    return;
  }
  const name = (data.attrName ?? "").toLowerCase();
  if (!URL_ATTRS.has(name)) return;
  const value = (data.attrValue ?? "").trim();
  // Images other than SVG (SVG can carry active content), plus audio and video.
  if (/^data:(image\/(?!svg)[a-z0-9.+-]+|audio\/[a-z0-9.+-]+|video\/[a-z0-9.+-]+);base64,[a-z0-9+/=\s]*$/i.test(value)) return;
  if (name === "href" && node.nodeName === "A" && /^https?:\/\//i.test(value)) return;
  data.keepAttr = false;
});
const BOOK_HTML_RULES = {
  // KaTeX's MathML output wraps each formula in <semantics> and keeps the TeX
  // source in <annotation encoding="application/x-tex">. DOMPurify drops both
  // by default, which leaves the TeX as bare text inside <math> (invalid MathML,
  // epubcheck RSC-005) and empties the alt text mathRaster.ts reads from the
  // annotation. <annotation> holds text only; <annotation-xml>, which can carry
  // HTML, stays forbidden.
  ADD_TAGS: ["semantics", "annotation"],
  FORBID_TAGS: ["style", "link", "meta", "base", "iframe", "frame", "frameset", "object", "embed", "form"],
  FORBID_ATTR: ["style"],
};

// Render a markdown string to a self-contained HTML fragment with:
//  - maths pre-rendered to MathML (KaTeX, output:"mathml") — no runtime JS, no CDN
//  - ```mermaid blocks delegated to the DiagramRenderer
//  - everything else via marked (GFM tables, code, blockquotes, …)
//
// Pinned to marked@18 + katex@0.17 to match the versions the app loads from
// CDN in mobile/src/components/contentHtml.ts, so artifact output tracks the
// in-app preview.
//
// A fresh Marked instance per call keeps the diagram closure isolated and avoids
// shared global renderer state.
export function renderMarkdown(md: string | null | undefined, diagrams: DiagramRenderer): string {
  const m = new Marked();
  const trustedDiagrams: string[] = [];
  // Per-call random token: book text cannot guess it, so it cannot ask for a diagram.
  const placeholderPrefix = `SBQ${randomUUID().replace(/-/g, "")}D`;
  // strict:false — render best-effort and don't warn on quirks in LLM-authored
  // LaTeX (e.g. a stray en-dash inside math); throwOnError:false keeps a bad
  // expression from failing the whole compile.
  m.use(markedKatex({ throwOnError: false, strict: false, output: "mathml" }));
  m.use({
    renderer: {
      // marked@10+ renderer overrides receive the parsed token object rather
      // than positional args (was `code(code, infostring)` etc. on marked@9).
      code({ text, lang }: Tokens.Code): string {
        const language = (lang ?? "").trim().split(/\s+/)[0];
        if (language === "mermaid") {
          // Our own diagram output: kept verbatim (including its comment markers) by
          // swapping it for a plain token until the book HTML has been sanitised.
          trustedDiagrams.push(diagrams.render(text));
          return `${placeholderPrefix}${trustedDiagrams.length - 1}END`;
        }
        if (language === "svg") {
          // Inline the LLM-authored SVG so SMIL/CSS animation works — mirror
          // the mobile reader (mobile/src/reader/sanitize.ts / markdown.ts).
          // Unlike the mobile WEB reader, which sits behind DOMPurify as a
          // second layer, the compiler has NO other sanitizer, AND this HTML
          // is rendered by headless Chromium for the PDF (which executes
          // <script>, on* handlers, javascript:/data: hrefs) and embedded
          // verbatim in the EPUB (opened in arbitrary third-party readers).
          // So this sanitize call is the ONLY thing standing between
          // model-authored SVG and real script execution — run it through
          // DOMPurify's svg profile (module-scope instance above, backed by
          // jsdom since Node has no native DOM). This does not port the
          // reader's extra animation-href/nested-data-URI hardening
          // (sanitize.ts) — the svg profile is the baseline fix; porting the
          // rest is a possible future hardening if it proves necessary here.
          const clean = purify.sanitize(text, { USE_PROFILES: { svg: true, svgFilters: true } });
          return `<figure class="anim-svg">${clean}</figure>`;
        }
        return `<pre><code>${escapeHtml(text)}</code></pre>`;
      },
      // Self-close void elements so output is well-formed XHTML (EPUB3 content
      // docs are parsed as XML — a bare <br>/<hr>/<img> would break the parse).
      br(): string {
        return "<br/>";
      },
      hr(): string {
        return "<hr/>";
      },
      image({ href, title, text }: Tokens.Image): string {
        const t = title ? ` title="${escapeHtml(title)}"` : "";
        return `<img src="${escapeHtml(href)}" alt="${escapeHtml(text)}"${t}/>`;
      },
      checkbox({ checked }: Tokens.Checkbox): string {
        return `<input ${checked ? 'checked="checked" ' : ""}disabled="disabled" type="checkbox"/>`;
      },
      // Add an (empty) <caption> so the table gets an auto-numbered "Table N."
      // label (CSS counter). Otherwise mirrors marked's default table markup —
      // marked@10+ hands `table()` the raw token (header/rows of cell tokens)
      // instead of pre-rendered header/body HTML strings (marked@9 shape), so
      // header/body are rebuilt here via the (un-overridden) default
      // tablerow()/tablecell() renderer methods.
      table(token: Tokens.Table): string {
        let headerHtml = "";
        for (const cell of token.header) headerHtml += this.tablecell(cell);
        const headerRow = this.tablerow({ text: headerHtml });

        let bodyHtml = "";
        for (const row of token.rows) {
          let rowHtml = "";
          for (const cell of row) rowHtml += this.tablecell(cell);
          bodyHtml += this.tablerow({ text: rowHtml });
        }
        const tbody = bodyHtml ? `<tbody>${bodyHtml}</tbody>` : "";
        return `<table>\n<caption></caption>\n<thead>\n${headerRow}</thead>\n${tbody}</table>\n`;
      },
    },
  });
  const html = m.parse(md ?? "", { async: false }) as string;
  // Self-close every void element in the FINAL html — crucially the raw
  // <br>/<img>/<hr> that LLM prose passes through verbatim. marked relays inline
  // HTML as-is, so the br()/hr()/image() renderer overrides above only cover the
  // markdown-*syntax* cases; a literal "<br>" the model typed slips straight
  // through. EPUB3 content docs are parsed as XML, where a bare <br> is a fatal
  // "mismatched tag" error — so normalise here. Idempotent on already-closed tags.
  //
  // DOMPurify returns HTML-serialised markup, which writes every U+00A0 as the
  // named entity `&nbsp;`. XML only knows amp/lt/gt/quot/apos, so `&nbsp;` in an
  // EPUB content doc is a fatal "entity not declared" error (epubcheck
  // RSC-016). It shows up whenever the prose has a no-break space (or types
  // `&nbsp;`) and in KaTeX MathML for `~`, `\ ` and spaces inside `\text{}`.
  // Put the character itself back.
  const sanitized = purify
    .sanitize(html, BOOK_HTML_RULES)
    .replace(/&nbsp;/g, "\u00a0")
    .replace(new RegExp(`${placeholderPrefix}(\\d+)END`, "g"), (_m, i: string) => trustedDiagrams[Number(i)] ?? "");
  return sanitized.replace(
    /(<(?:br|hr|img|input|col|area|base|embed|source|track|wbr|meta|link)\b[^>]*?)\s*\/?>/gi,
    "$1/>",
  );
}
