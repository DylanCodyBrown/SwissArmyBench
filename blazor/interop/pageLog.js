// pageLog.js: what this page sees of its own life, for the beta log (POST /beta/page-events; the server redacts
// and keeps each event only in its own shape, domain/beta_log.py page_events). Loaded before Blazor, so it sees
// the page's start too. The owner, 2026-12-01: "several crashes and reloads that were not captured" / "slow to
// click anything".
//
//   error, rejection   a script's error or an unhandled promise rejection (its words and stack frames)
//   dotnet             a .NET exception that reached the page (Blazor writes it to the console as crit: or fail:)
//   error-ui           the "Something went wrong in the page" bar shown
//   reload             the page started again: asked (F5, the bar's Reload) or not (the page before it ended
//                      without saying goodbye: its process crashed or was killed)
//   navigation         a move between pages (from, to) and the milliseconds until the page settled
//   timing             a click to the page's first change (first_ms) and to it settling (settled_ms), by the
//                      element's kind and classes only, never its words
//   socket             the live connection dropped (how long it lived, its close code) and back (after tries)
//   window, boot       the window opened (how long the app took to draw) and closed
//   longtask           the page's own thread held past 100 ms (nothing answers then: no hover, no click), with
//                      the last thing clicked before it
//
// And the thin progress bar at the top of every page: shown while any call to the server has run past 300 ms
// (background work never locks the app: State/AppLock does that, for what the user must wait for).
//
// Events wait in this browser's storage and go every few seconds once the page's session is open, so what
// happened just before a reload or a crash goes with the next start. Nothing here holds a value or a name.
(() => {
  const KEY = "sab.pagelog.queue";
  const MOST = 200;
  const SETTLE_MS = 150;
  const GIVE_UP_MS = 15000;
  const LONG_TASK_MS = 100;
  const PROGRESS_MS = 300;
  let ready = false;
  let sending = false;

  const read = () => {
    try {
      return JSON.parse(localStorage.getItem(KEY) || "[]");
    } catch {
      return [];
    }
  };
  const write = (queue) => {
    try {
      localStorage.setItem(KEY, JSON.stringify(queue.slice(-MOST)));
    } catch {
      /* storage blocked: the events go now or never */
    }
  };
  /** The page's word: the first part of the address under /blazor/ (tables, scripts...), never more. */
  const pageWord = (path = location.pathname) => (path.replace(/^\/blazor\/?/, "").split("/")[0] || "home").slice(0, 40);
  /** The window's kind: a popped-out window by what it holds (page, table, doc), never its name. */
  const windowWord = () => {
    const name = window.name || "";
    return name.startsWith("sab-pop:") ? `pop-${name.split(":")[1] || ""}` : name.replace(/[^\w-]/g, "").slice(0, 30);
  };

  function push(event) {
    const queue = read();
    queue.push({ at: new Date().toISOString(), page: pageWord(), window: windowWord(), ...event });
    write(queue);
  }

  async function flush(leaving = false) {
    if (!ready || sending) return;
    const queue = read();
    if (!queue.length) return;
    sending = true;
    try {
      const answer = await fetch("/beta/page-events", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ events: queue.slice(0, 100) }),
        keepalive: leaving,
      });
      // Sent (or refused for good: a 4xx will not get better): taken off the queue. A 5xx or no answer waits.
      if (answer.status < 500) write(read().slice(queue.slice(0, 100).length));
    } catch {
      /* the server is away: the queue waits for the next start */
    } finally {
      sending = false;
    }
  }

  // ----- errors -----
  window.addEventListener("error", (e) => {
    if (e.message) push({ what: "error", message: String(e.message), stack: e.error?.stack || "" });
  });
  window.addEventListener("unhandledrejection", (e) => {
    const reason = e.reason;
    push({ what: "rejection", message: String(reason?.message ?? reason ?? ""), stack: reason?.stack || "" });
  });
  const consoleError = console.error.bind(console);
  console.error = (...args) => {
    const text = args.map((a) => (a instanceof Error ? `${a.message}\n${a.stack}` : String(a))).join(" ");
    if (/^\s*(crit|fail):|Unhandled exception/i.test(text)) {
      const [first, ...rest] = text.split("\n");
      push({ what: "dotnet", message: first, stack: rest.join("\n"), category: (/\[(\d+)\]/.exec(first) || [])[1] || "" });
    }
    consoleError(...args);
  };
  const watchErrorBar = () => {
    const bar = document.getElementById("blazor-error-ui");
    if (!bar) return;
    let shown = false;
    new MutationObserver(() => {
      const now = getComputedStyle(bar).display !== "none";
      if (now && !shown) push({ what: "error-ui", message: "The page showed: Something went wrong in the page." });
      shown = now;
    }).observe(bar, { attributes: true, attributeFilter: ["style", "class"] });
    bar.querySelector(".reload")?.addEventListener("click", () => window.sabLog.asked());
  };

  // ----- reloads: asked or not -----
  const ASKED = "sab.reload.asked";
  const ALIVE = "sab.page.alive";
  try {
    const kind = performance.getEntriesByType("navigation")[0]?.type || "navigate";
    const asked = sessionStorage.getItem(ASKED) === "1";
    const unclean = sessionStorage.getItem(ALIVE) === "1"; // the page before never said goodbye
    if (kind === "reload" || unclean) push({ what: "reload", asked: asked || (kind === "reload" && !unclean) });
    sessionStorage.removeItem(ASKED);
    sessionStorage.setItem(ALIVE, "1");
  } catch {
    /* no session storage: no reload told apart */
  }
  window.addEventListener("keydown", (e) => {
    if (e.key === "F5" || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "r")) window.sabLog.asked();
  }, true);
  window.addEventListener("pagehide", () => {
    try {
      sessionStorage.removeItem(ALIVE);
    } catch {
      /* nothing to say */
    }
    push({ what: "window", event: "close" });
    flush(true);
  });

  // ----- how long the page takes to answer: a click, a move between pages -----
  let changed = 0; // the last change the page made to itself
  // The waiting mark's own class changes (below) are not the page answering.
  const ours = (r) =>
    r.type === "attributes" && r.attributeName === "class" &&
    (r.target === document.documentElement || r.target.classList?.contains("sab-waiting") || (r.oldValue || "").includes("sab-waiting"));
  new MutationObserver((records) => {
    if (!records.every(ours)) changed = performance.now();
  }).observe(document.documentElement, {
    childList: true, subtree: true, attributes: true, characterData: true, attributeOldValue: true,
  });

  /** From `began`: the first change the page made, then the time it stopped changing (SETTLE_MS of quiet). */
  function measure(began, done) {
    let first = null;
    const look = () => {
      const now = performance.now();
      if (first === null && changed > began) first = changed - began;
      if (first !== null && now - changed >= SETTLE_MS) return done(Math.round(first), Math.round(changed - began));
      if (now - began > GIVE_UP_MS) return done(first === null ? null : Math.round(first), Math.round(now - began));
      setTimeout(look, 30);
    };
    setTimeout(look, 30);
  }

  /** A clicked element by its kind and its first classes only (`button.rail-item`), never its words. */
  function actionOf(target) {
    const el = target?.closest?.("button, a, [role=button], [role=tab], [role=menuitem], fluent-button");
    if (!el) return null;
    const classes = [...el.classList].filter((c) => !/\d{3,}/.test(c)).slice(0, 2).join(".");
    return `${el.tagName.toLowerCase()}${classes ? `.${classes}` : ""}${el.getAttribute("role") ? `[${el.getAttribute("role")}]` : ""}`;
  }

  document.addEventListener("pointerdown", (e) => {
    const action = actionOf(e.target);
    if (!action) return;
    const began = performance.now();
    measure(began, (first, settled) => push({ what: "timing", action, first_ms: first ?? -1, settled_ms: settled }));
  }, true);

  // Every click answers (2026-12-01: "slow to click anything"): a button the page has not changed for within
  // WAITING_MS of its click is marked waiting (a spinner beside it, the pointer busy) until the page changes.
  const WAITING_MS = 120;
  document.addEventListener("click", (e) => {
    const el = e.target?.closest?.("button, [role=button], [role=menuitem], a.btn");
    if (!el || el.disabled) return;
    const clicked = performance.now();
    setTimeout(() => {
      if (changed > clicked) return; // the page answered already
      el.classList.add("sab-waiting");
      document.documentElement.classList.add("sab-waiting-any");
      const done = () => {
        el.classList.remove("sab-waiting");
        document.documentElement.classList.remove("sab-waiting-any");
      };
      const look = () => (changed > clicked + WAITING_MS || performance.now() - clicked > GIVE_UP_MS ? done() : setTimeout(look, 50));
      setTimeout(look, 50);
    }, WAITING_MS);
  }, true);

  let where = pageWord();
  const moved = () => {
    const to = pageWord();
    if (to === where) return;
    const from = where;
    where = to;
    const began = performance.now();
    measure(began, (_, settled) => push({ what: "navigation", from, to, ms: settled }));
  };
  for (const name of ["pushState", "replaceState"]) {
    const original = history[name].bind(history);
    history[name] = (...args) => {
      const answer = original(...args);
      moved();
      return answer;
    };
  }
  window.addEventListener("popstate", moved);

  // ----- the page's start: when the app first drew over "Opening Swiss Army Bench…" -----
  const boot = () => {
    const app = document.getElementById("app");
    if (!app) return;
    const drawn = () => {
      if (app.querySelector(".boot")) return false;
      const wasm = performance.getEntriesByType("resource").filter((r) => /\.wasm(\?|$)/.test(r.name));
      push({
        what: "boot",
        ms: Math.round(performance.now()),
        wasm_ms: Math.round(wasm.reduce((most, r) => Math.max(most, r.responseEnd), 0)),
      });
      push({ what: "window", event: "open" });
      return true;
    };
    if (drawn()) return;
    const watch = new MutationObserver(() => drawn() && watch.disconnect());
    watch.observe(app, { childList: true, subtree: true });
  };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      watchErrorBar();
      boot();
    });
  } else {
    watchErrorBar();
    boot();
  }

  // ----- the page's own thread held: a long task -----
  let lastAction = "";
  document.addEventListener("pointerdown", (e) => {
    lastAction = actionOf(e.target) || lastAction;
  }, true);
  try {
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        if (entry.duration >= LONG_TASK_MS) push({ what: "longtask", ms: Math.round(entry.duration), action: lastAction });
      }
    }).observe({ type: "longtask", buffered: true });
  } catch {
    /* a browser with no long task timing */
  }

  // ----- the thin progress bar: a call to the server running past PROGRESS_MS -----
  const running = new Map();
  let callId = 0;
  const bar = () => {
    let el = document.getElementById("sab-progress");
    if (!el && document.body) {
      el = document.createElement("div");
      el.id = "sab-progress";
      el.setAttribute("aria-hidden", "true");
      document.body.append(el);
    }
    return el;
  };
  const showBar = () => {
    const now = performance.now();
    const on = [...running.values()].some((began) => now - began >= PROGRESS_MS);
    bar()?.classList.toggle("on", on);
  };
  setInterval(showBar, 100);
  const nativeFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const url = typeof input === "string" ? input : input?.url || "";
    if (url.includes("/beta/page-events")) return nativeFetch(input, init);
    const id = ++callId;
    running.set(id, performance.now());
    return nativeFetch(input, init).finally(() => {
      running.delete(id);
      showBar();
    });
  };

  setInterval(() => flush(), 5000);

  window.sabLog = {
    /** The page's session is open (shell.js openSession): the queue may go now. */
    ready() {
      ready = true;
      flush();
    },
    /** The next start is a reload the user (or the app) asked for. */
    asked() {
      try {
        sessionStorage.setItem(ASKED, "1");
      } catch {
        /* nothing to mark */
      }
    },
    /** The live socket (shell.js live): dropped after `seconds` with `code`, or back after `tries`. */
    socket(event, fields) {
      push({ what: "socket", event, ...fields });
    },
    push,
  };
})();
