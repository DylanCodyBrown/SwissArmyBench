// documents.js: a text document's tab on the Scripts page (Pages/Workbench/Docs): the Markdown reader's clicks and
// keys (a block becomes its source text; a task box ticks; a link opens), its code blocks coloured, the walled-off
// frame an HTML page or an SVG picture is drawn in, the preview scrolling with its source, a diagram's picture.
import { toPng } from "html-to-image";

// The page's own codeEditor.js beside this file (one Monaco for the page), never bundled in here.
let editors = null;
const codeEditor = () => (editors ??= import(new URL("./codeEditor.js", import.meta.url).href));

// ===== the Markdown reader =====

/**
 * The reader's own clicks and keys, told to C# by block: Edit(block) for a click on a block's words (never while
 * text is being selected), Tick(block, task) for a task box, Follow(href) for a link to another file of the
 * project; a web link opens as any link does. Enter or F2 on a focused block edits it.
 */
export function reader(host, dotnet) {
  const blockOf = (node) => node.closest?.("[data-block]");
  const click = (event) => {
    const target = event.target instanceof Element ? event.target : null;
    const block = target ? blockOf(target) : null;
    if (!target || !block || !host.contains(block) || target.closest("textarea")) return;
    const index = Number(block.dataset.block);
    const box = target.closest("input[data-task]");
    if (box) {
      event.preventDefault(); // the file says whether it is ticked: drawn again from it
      dotnet.invokeMethodAsync("Tick", index, Number(box.dataset.task)).catch(() => {});
      return;
    }
    const link = target.closest("a[href]");
    if (link) {
      const href = link.getAttribute("href") ?? "";
      if (link.dataset.file !== undefined) {
        event.preventDefault();
        dotnet.invokeMethodAsync("Follow", href).catch(() => {});
      }
      return; // a web link opens by itself
    }
    if (host.dataset.editable !== "true" || (window.getSelection()?.toString() ?? "").length > 0) return;
    dotnet.invokeMethodAsync("Edit", index).catch(() => {});
  };
  const key = (event) => {
    const block = event.target instanceof Element && event.target.matches("[data-block]") ? event.target : null;
    if (!block || host.dataset.editable !== "true" || (event.key !== "Enter" && event.key !== "F2")) return;
    event.preventDefault();
    dotnet.invokeMethodAsync("Edit", Number(block.dataset.block)).catch(() => {});
  };
  // Annotate… on the rendered text (2026-12-02): a right click on a selection inside the reader names its blocks'
  // lines and the words selected (C# shows the menu; the server finds the words in the source past the marks).
  const menu = (event) => {
    const chosen = window.getSelection();
    const words = chosen?.toString() ?? "";
    if (host.dataset.annotate !== "true" || !chosen || chosen.rangeCount === 0 || words.trim().length === 0) return;
    const range = chosen.getRangeAt(0);
    const startNode = range.startContainer instanceof Element ? range.startContainer : range.startContainer.parentElement;
    const endNode = range.endContainer instanceof Element ? range.endContainer : range.endContainer.parentElement;
    const first = startNode?.closest("[data-block]");
    const last = endNode?.closest("[data-block]") ?? first;
    if (!first || !host.contains(first) || !last || !host.contains(last)) return;
    event.preventDefault();
    dotnet.invokeMethodAsync("AnnotateAsk", Number(first.dataset.line), Number(last.dataset.end ?? last.dataset.line), words, event.clientX, event.clientY).catch(() => {});
  };
  // The pointer over a highlighted annotation: its notes told to C# (the hover); leaving them, after a moment, so
  // the pointer can reach the hover itself.
  let leaving = 0;
  let over = "";
  const hover = (event) => {
    const mark = event.target instanceof Element ? event.target.closest("[data-annot-ids]") : null;
    const ids = mark && host.contains(mark) ? mark.dataset.annotIds : "";
    if (ids === over) return;
    clearTimeout(leaving);
    over = ids;
    if (ids) {
      const box = mark.getBoundingClientRect();
      dotnet.invokeMethodAsync("MarkHover", ids.split(",").map(Number), event.clientX, box.bottom + 4).catch(() => {});
    } else {
      leaving = setTimeout(() => dotnet.invokeMethodAsync("MarkHover", [], 0, 0).catch(() => {}), 350);
    }
  };
  host.addEventListener("click", click);
  host.addEventListener("keydown", key);
  host.addEventListener("contextmenu", menu);
  host.addEventListener("mouseover", hover);
  host.addEventListener("mouseleave", hover);
  return {
    stop: () => {
      clearTimeout(leaving);
      host.removeEventListener("click", click);
      host.removeEventListener("keydown", key);
      host.removeEventListener("contextmenu", menu);
      host.removeEventListener("mouseover", hover);
      host.removeEventListener("mouseleave", hover);
    },
  };
}

// What the rendered Markdown does not show (domain/annotations.py _HIDDEN, the same rule): a link's address, list,
// quote and heading marks at a line's start, a task's box, emphasis and code marks, a table's pipes.
const HIDDEN = /\]\([^)\n]*\)|^[ \t]*(?:[-*+][ \t]+(?:\[[ xX]\][ \t]+)?|\d+[.)][ \t]+(?:\[[ xX]\][ \t]+)?|>[ \t]?|#{1,6}[ \t]+)|[*_`~|[\]!]/gm;
const plain = (text) => text.replace(HIDDEN, "").replace(/\s+/g, " ").trim();

/** The text nodes of a block, their words joined as the reader reads them (each run of white space one space), and
 *  each kept character's node and offset. */
function wordsOf(block) {
  const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT, {
    acceptNode: (node) => (node.parentElement?.closest("textarea, svg, .md-block-hint") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  let text = "";
  const where = [];
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const value = node.nodeValue ?? "";
    for (let i = 0; i < value.length; i++) {
      const space = /\s/.test(value[i]);
      if (space && (text.length === 0 || text.endsWith(" "))) continue;
      text += space ? " " : value[i];
      where.push([node, i]);
    }
  }
  return { text, where };
}

/** One stretch of a block's text wrapped in marks (a mark a text node it crosses). */
function wrap(where, from, to, ids) {
  const pieces = new Map();
  for (let i = from; i <= to; i++) {
    const [node, at] = where[i];
    const piece = pieces.get(node) ?? [at, at];
    pieces.set(node, [Math.min(piece[0], at), Math.max(piece[1], at)]);
  }
  for (const [node, [start, end]] of pieces) {
    const range = document.createRange();
    range.setStart(node, start);
    range.setEnd(node, end + 1);
    const mark = document.createElement("mark");
    mark.className = "md-annot";
    mark.dataset.annotIds = ids;
    range.surroundContents(mark);
  }
}

/**
 * The open annotations highlighted in the rendered Markdown (2026-12-02): each note's text found in the block its
 * lines are in (past the Markdown's marks); not found, its whole block marked. Marks drawn before are taken away
 * first (the reader draws again after an edit).
 */
export function marks(host, notes, key) {
  if (!host) return;
  // Drawn already for these notes on this text, and still there (Blazor may have drawn a block again): nothing to do.
  const drawn = host.querySelectorAll("mark.md-annot, .md-annot-block").length;
  if (key && host.dataset.marked === key && drawn === Number(host.dataset.marks ?? -1)) return;
  for (const mark of host.querySelectorAll("mark.md-annot")) mark.replaceWith(...mark.childNodes);
  for (const block of host.querySelectorAll("[data-block]")) {
    block.classList.remove("md-annot-block");
    delete block.dataset.annotIds;
    for (const child of block.children) child.normalize();
  }
  for (const note of notes ?? []) {
    const blocks = [...host.querySelectorAll("[data-block]")].filter((b) => Number(b.dataset.line) <= note.end && Number(b.dataset.end ?? b.dataset.line) >= note.line);
    const wanted = plain(note.text ?? "");
    let found = false;
    for (const block of blocks) {
      if (!wanted) break;
      const { text, where } = wordsOf(block);
      const at = text.indexOf(wanted);
      if (at < 0) continue;
      wrap(where, at, at + wanted.length - 1, String(note.id));
      found = true;
      break;
    }
    if (!found && blocks[0]) {
      blocks[0].classList.add("md-annot-block");
      blocks[0].dataset.annotIds = [blocks[0].dataset.annotIds, note.id].filter(Boolean).join(",");
    }
  }
  host.dataset.marked = key ?? "";
  host.dataset.marks = String(host.querySelectorAll("mark.md-annot, .md-annot-block").length);
}

/** A full-screen reader's Escape: told to C# unless an editor, a box or a menu has it (they use Escape themselves). */
export function escapes(host, dotnet) {
  const key = (event) => {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    const target = event.target instanceof Element ? event.target : null;
    if (target?.closest(".monaco-editor, textarea, input, [role=dialog], [role=menu]")) return;
    dotnet.invokeMethodAsync("Escape").catch(() => {});
  };
  document.addEventListener("keydown", key);
  return { stop: () => document.removeEventListener("keydown", key) };
}

/** The block being edited: its box as tall as its text, the cursor in it. */
export function editing(box) {
  if (!box) return;
  const fit = () => {
    box.style.height = "auto";
    box.style.height = `${box.scrollHeight + 2}px`;
  };
  box.addEventListener("input", fit);
  fit();
  box.focus();
  box.setSelectionRange(box.value.length, box.value.length);
}

/** Every fenced code block under `root` coloured once (Monaco's colouriser, loaded only when a block shows). */
export async function highlight(root) {
  const blocks = [...(root?.querySelectorAll("pre code[data-lang]:not([data-coloured])") ?? [])];
  if (blocks.length === 0) return;
  const editor = await codeEditor();
  for (const block of blocks) {
    block.dataset.coloured = "1";
    try {
      block.innerHTML = await editor.colorize(block.textContent ?? "", block.dataset.lang, document.documentElement.dataset.theme);
    } catch {
      /* left plain: its text is already shown */
    }
  }
}

// ===== the walled-off frame (an HTML page, an SVG picture) =====

/**
 * A page drawn in a frame of its own: the HTML cells' frame (/blazor/design.html: sandboxed without the app's
 * origin, its policy letting nothing load over the network), so a script in the file cannot reach the app, its
 * cookie, its storage or the user's data. A new frame each time: the old page's scripts stop.
 */
export function frame(stage) {
  let shown = null;
  let html = "";
  const listener = (event) => {
    if (shown && event.source === shown.contentWindow && event.data === "sab-design-ready") shown.contentWindow.postMessage(html, "*");
  };
  window.addEventListener("message", listener);
  return {
    show: (next) => {
      html = next;
      const fresh = document.createElement("iframe");
      fresh.className = "wb-preview-frame";
      fresh.setAttribute("sandbox", "allow-scripts");
      fresh.title = "Preview";
      fresh.referrerPolicy = "no-referrer";
      fresh.src = "/blazor/design.html";
      shown = fresh;
      stage.replaceChildren(fresh);
    },
    stop: () => {
      window.removeEventListener("message", listener);
      shown = null;
      stage.replaceChildren();
    },
  };
}

// ===== source beside preview =====

/** Split view: the preview scrolls with its source and the source with its preview (by how far down each is). */
export async function link(source, preview) {
  const editor = await codeEditor();
  let from = "";
  let quiet = 0;
  const lead = (who) => {
    if (from && from !== who && performance.now() < quiet) return false;
    from = who;
    quiet = performance.now() + 120;
    return true;
  };
  const scroll = editor.scrollLink(source, (part) => {
    if (lead("source")) preview.scrollTop = part * Math.max(0, preview.scrollHeight - preview.clientHeight);
  });
  const follow = () => {
    const most = preview.scrollHeight - preview.clientHeight;
    if (most > 0 && lead("preview")) scroll?.to(preview.scrollTop / most);
  };
  preview.addEventListener("scroll", follow, { passive: true });
  return {
    stop: () => {
      preview.removeEventListener("scroll", follow);
      scroll?.stop();
    },
  };
}

/** A preview's problem marked on its source's line (none: the mark taken away). */
export async function problem(source, line, message) {
  if (!source) return;
  (await codeEditor()).previewProblem(source, line ?? 0, message ?? "");
}

// ===== a diagram's picture =====

/** The drawn diagram as SVG text ("" when nothing is drawn). */
export function svgOf(host) {
  const svg = host?.querySelector("svg");
  if (!svg) return "";
  const copy = svg.cloneNode(true);
  copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  return new XMLSerializer().serializeToString(copy);
}

/** The drawn diagram as a PNG (base64, no prefix; "" when nothing is drawn), on the page's own background. */
export async function pngOf(host) {
  const svg = host?.querySelector("svg");
  if (!svg) return "";
  const url = await toPng(host, { pixelRatio: 2, cacheBust: false, backgroundColor: getComputedStyle(document.body).backgroundColor });
  return url.slice(url.indexOf(",") + 1);
}
