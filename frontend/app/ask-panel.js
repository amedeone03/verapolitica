/**
 * Ask VeraPolitica side panel / mobile drawer (Milestone 6).
 *
 * Session-local conversation is display-only. Each request is a fresh POST /ask
 * over published data; prior turns are never sent as factual context.
 */

const SESSION_KEY = "verapolitica.ask.panel.thread.v1";
const MAX_TURNS = 8;

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function safeExternalUrl(value) {
  try {
    const url = new URL(String(value || ""), window.location.origin);
    if (url.protocol === "https:") return url.href;
    if (
      url.protocol === "http:" &&
      (url.hostname === "dati.camera.it" || url.hostname === "dati.senato.it")
    ) {
      url.protocol = "https:";
      return url.href;
    }
  } catch {
    /* ignore */
  }
  return null;
}

/** Allow only same-origin app relative links (no javascript:). */
function safeInternalHref(value) {
  const raw = String(value || "").trim();
  if (!raw || raw.startsWith("javascript:") || raw.startsWith("data:")) return null;
  try {
    const url = new URL(raw, window.location.origin);
    if (url.origin !== window.location.origin) return null;
    if (!url.pathname.startsWith("/app") && url.pathname !== "/" && !url.pathname.endsWith("/app/")) {
      // Accept ./?… and /app/?… style links used by Ask results.
      if (!(raw.startsWith("./") || raw.startsWith("?") || raw.startsWith("/app"))) return null;
    }
    return `${url.pathname}${url.search}${url.hash}` || "./";
  } catch {
    if (raw.startsWith("./?") || raw.startsWith("?")) return raw.startsWith("?") ? `./${raw}` : raw;
    return null;
  }
}

function resultHref(item) {
  if (item?.url) return safeInternalHref(item.url) || safeExternalUrl(item.url);
  if (item?.type === "politician" && item.id != null) {
    return `./?politician=${encodeURIComponent(item.id)}`;
  }
  if (item?.id != null) {
    return `./?proposal=${encodeURIComponent(item.id)}`;
  }
  return null;
}

function pinnedPledgeIds(payload) {
  return (payload?.results || [])
    .filter((item) => item.type === "pledge" && Number.isInteger(item.id))
    .map((item) => item.id)
    .slice(0, 12);
}

function loadThread() {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((turn) => turn && typeof turn.question === "string" && turn.payload)
      .slice(-MAX_TURNS);
  } catch {
    return [];
  }
}

function saveThread(thread) {
  try {
    sessionStorage.setItem(SESSION_KEY, JSON.stringify(thread.slice(-MAX_TURNS)));
  } catch {
    /* private mode / quota */
  }
}

function clearThreadStorage() {
  try {
    sessionStorage.removeItem(SESSION_KEY);
  } catch {
    /* ignore */
  }
}

function parseAskLink(anchor) {
  try {
    const url = new URL(anchor.href, window.location.origin);
    if (!url.searchParams.has("view") || url.searchParams.get("view") !== "ask") return null;
    return {
      question: url.searchParams.get("question") || "",
      prefill: url.searchParams.get("prefill") || "",
    };
  } catch {
    return null;
  }
}

function iconClose() {
  return `<svg class="icon" aria-hidden="true" focusable="false" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>`;
}

function iconAsk() {
  return `<svg class="icon" aria-hidden="true" focusable="false" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/></svg>`;
}

function renderTurn(turn) {
  const payload = turn.payload || {};
  const rows = payload.results || [];
  const sources = payload.sources || [];
  const noProof = !rows.length && !sources.length;
  const insufficient =
    payload.intent === "unsupported" ||
    noProof ||
    payload.fallback === true && !rows.length;

  const chips = [
    ...rows.slice(0, 4).map((item) => {
      const href = resultHref(item);
      const title = escapeHtml(item.title || "Scheda");
      return href
        ? `<a class="ask-panel-chip" href="${escapeHtml(href)}">${title}</a>`
        : `<span class="ask-panel-chip">${title}</span>`;
    }),
    ...sources.slice(0, 3).map((source) => {
      const url = safeExternalUrl(source.url);
      const title = escapeHtml(source.title || "Fonte ufficiale");
      return url
        ? `<a class="ask-panel-chip is-source" href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${title}</a>`
        : `<span class="ask-panel-chip is-source">${title}</span>`;
    }),
  ].join("");

  const evidence = insufficient
    ? `<p class="ask-panel-status is-empty-evidence" role="status">Prove insufficienti nei dati pubblicati. VeraPolitica non inventa fatti mancanti.</p>`
    : "";

  const note = payload.generated_by_ai
    ? "Testo generato automaticamente su dati verificati."
    : payload.fallback
      ? "Risposta deterministica (fallback) sui dati pubblicati."
      : "Risposta dai dati pubblicati da VeraPolitica.";

  return `<article class="ask-panel-turn">
    <p class="ask-panel-turn-q">${escapeHtml(turn.question)}</p>
    <p class="ask-panel-answer">${escapeHtml(payload.answer || "")}</p>
    ${evidence}
    ${chips ? `<div class="ask-panel-chip-row">${chips}</div>` : ""}
    <p class="ask-panel-meta">${escapeHtml(note)}</p>
  </article>`;
}

function buildDom() {
  const root = document.createElement("div");
  root.className = "ask-panel-root";
  root.dataset.askPanel = "true";
  root.innerHTML = `
    <button type="button" class="ask-panel-fab" data-ask-panel-open aria-haspopup="dialog" aria-controls="ask-panel-dialog">
      ${iconAsk()}<span>Chiedi</span>
    </button>
    <button type="button" class="ask-panel-backdrop" data-ask-panel-close tabindex="-1" aria-label="Chiudi il pannello"></button>
    <aside id="ask-panel-dialog" class="ask-panel" role="dialog" aria-modal="true" aria-labelledby="ask-panel-title" hidden>
      <header class="ask-panel-header">
        <div>
          <h2 id="ask-panel-title" class="ask-panel-title">Chiedi a VeraPolitica</h2>
          <p class="ask-panel-sub">Solo schede e fonti già pubblicate. La cronologia in questo pannello non è una fonte.</p>
        </div>
        <button type="button" class="ask-panel-close" data-ask-panel-close aria-label="Chiudi">${iconClose()}</button>
      </header>
      <div class="ask-panel-thread" data-ask-panel-thread tabindex="-1"></div>
      <div class="ask-panel-footer">
        <p class="ask-panel-status" data-ask-panel-status hidden role="status"></p>
        <form class="ask-panel-form" data-ask-panel-form>
          <label for="ask-panel-question">Domanda</label>
          <textarea id="ask-panel-question" name="question" maxlength="500" rows="3" placeholder="Es. Quali promesse di Giorgia Meloni sono ancora in corso?" required></textarea>
          <div class="ask-panel-actions">
            <button type="submit" class="ask-panel-submit" data-ask-panel-submit>Chiedi</button>
            <button type="button" class="ask-panel-clear" data-ask-panel-clear>Svuota filo</button>
          </div>
        </form>
        <p class="ask-panel-note">Ogni domanda interroga di nuovo i dati pubblicati. Il filo qui è solo di lettura in questa sessione.</p>
      </div>
    </aside>
  `;
  return root;
}

/**
 * @param {{ ask: (question: string, opts?: { pledge_ids?: number[] }) => Promise<object> }} options
 */
export function mountAskPanel({ ask }) {
  if (typeof ask !== "function") {
    throw new Error("mountAskPanel requires ask(question) bound to POST /ask");
  }
  if (document.querySelector("[data-ask-panel]")) {
    return document.querySelector("[data-ask-panel]");
  }

  const root = buildDom();
  document.body.appendChild(root);

  const dialog = root.querySelector("#ask-panel-dialog");
  const fab = root.querySelector("[data-ask-panel-open]");
  const threadEl = root.querySelector("[data-ask-panel-thread]");
  const statusEl = root.querySelector("[data-ask-panel-status]");
  const form = root.querySelector("[data-ask-panel-form]");
  const field = root.querySelector("#ask-panel-question");
  const submit = root.querySelector("[data-ask-panel-submit]");
  const clearBtn = root.querySelector("[data-ask-panel-clear]");

  let open = false;
  let busy = false;
  let lastFocus = null;
  let thread = loadThread();

  const setStatus = (message, { error = false, evidence = false } = {}) => {
    if (!message) {
      statusEl.hidden = true;
      statusEl.textContent = "";
      statusEl.className = "ask-panel-status";
      return;
    }
    statusEl.hidden = false;
    statusEl.textContent = message;
    statusEl.className = `ask-panel-status${error ? " is-error" : ""}${evidence ? " is-empty-evidence" : ""}`;
  };

  const paintThread = () => {
    if (!thread.length) {
      threadEl.innerHTML = `<p class="ask-panel-empty">Fai una domanda su politici, promesse, stati, temi o fonti già pubblicate. Se manca la prova, VeraPolitica lo dice.</p>`;
      return;
    }
    threadEl.innerHTML = thread.map(renderTurn).join("");
    threadEl.scrollTop = threadEl.scrollHeight;
  };

  const focusable = () =>
    [...dialog.querySelectorAll(
      'button:not([disabled]), [href], textarea, input, select, [tabindex]:not([tabindex="-1"])',
    )].filter((el) => !el.hasAttribute("disabled") && el.offsetParent !== null);

  const trapFocus = (event) => {
    if (!open || event.key !== "Tab") return;
    const nodes = focusable();
    if (!nodes.length) return;
    const first = nodes[0];
    const last = nodes[nodes.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  const close = () => {
    if (!open) return;
    open = false;
    root.classList.remove("is-open");
    dialog.hidden = true;
    fab.hidden = false;
    fab.setAttribute("aria-expanded", "false");
    document.body.style.removeProperty("overflow");
    if (lastFocus && typeof lastFocus.focus === "function") {
      try {
        lastFocus.focus();
      } catch {
        /* ignore */
      }
    }
  };

  const openPanel = ({ question = "", prefill = "", submitQuestion = false } = {}) => {
    lastFocus = document.activeElement;
    open = true;
    root.classList.add("is-open");
    dialog.hidden = false;
    fab.hidden = true;
    fab.setAttribute("aria-expanded", "true");
    document.body.style.overflow = "hidden";
    paintThread();
    setStatus("");
    if (question) field.value = question;
    else if (prefill && !field.value) field.value = prefill;
    queueMicrotask(() => {
      field.focus();
      if (submitQuestion && question) form.requestSubmit();
    });
  };

  const runAsk = async (question) => {
    const q = String(question || "").trim();
    if (!q) {
      setStatus("Scrivi una domanda.", { error: true });
      field.focus();
      return;
    }
    if (busy) return;
    busy = true;
    submit.disabled = true;
    setStatus("Sto cercando nei dati pubblicati…");
    // Pin IDs only from the last turn for follow-up convenience — never send
    // prior answers/text as retrieval context (session UI is not a source).
    const pin = thread.length ? pinnedPledgeIds(thread[thread.length - 1].payload) : [];
    try {
      const payload = await ask(q, { pledge_ids: pin });
      thread.push({ question: q, payload });
      if (thread.length > MAX_TURNS) thread = thread.slice(-MAX_TURNS);
      saveThread(thread);
      paintThread();
      field.value = "";
      const noProof = !(payload.results || []).length && !(payload.sources || []).length;
      if (payload.intent === "unsupported" || noProof) {
        setStatus("Prove insufficienti o domanda fuori perimetro.", { evidence: true });
      } else {
        setStatus("");
      }
    } catch (error) {
      const invalid = error?.status === 422 || error?.message === "invalid_question";
      setStatus(
        invalid
          ? "La domanda non è valida. Usa una domanda breve su dati pubblicati."
          : "La risposta non è al momento disponibile. Riprova tra poco.",
        { error: true },
      );
    } finally {
      busy = false;
      submit.disabled = false;
    }
  };

  fab.addEventListener("click", () => openPanel());
  root.querySelectorAll("[data-ask-panel-close]").forEach((el) => {
    el.addEventListener("click", () => close());
  });
  clearBtn.addEventListener("click", () => {
    thread = [];
    clearThreadStorage();
    paintThread();
    setStatus("Filo svuotato. Non era una fonte fattuale.");
    field.focus();
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    runAsk(field.value);
  });
  dialog.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      close();
      return;
    }
    trapFocus(event);
  });

  document.addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target.closest("a[href]") : null;
    if (!target) return;
    const parsed = parseAskLink(target);
    if (!parsed) return;
    event.preventDefault();
    openPanel({
      question: parsed.question,
      prefill: parsed.prefill,
      submitQuestion: Boolean(parsed.question),
    });
  });

  // Deep link: open panel alongside the full-page Ask view. Autosubmit stays on
  // showAsk so question= is not double-posted.
  const params = new URLSearchParams(window.location.search);
  if (params.get("view") === "ask") {
    openPanel({
      question: params.get("question") || "",
      prefill: params.get("prefill") || "",
      submitQuestion: false,
    });
  } else {
    paintThread();
  }

  fab.setAttribute("aria-expanded", "false");
  return root;
}

export const __askPanelTestUtils = {
  escapeHtml,
  safeExternalUrl,
  safeInternalHref,
  SESSION_KEY,
};
