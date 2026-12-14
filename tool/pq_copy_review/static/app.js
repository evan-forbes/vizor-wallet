(() => {
  const state = {
    data: null,
    mode: "screen", // screen | all | consistency | export
    activeScreenId: "home_nav",
    activeCaptureIdx: {},
    formFactor: "desktop", // desktop | mobile
    theme: "dark", // dark | light
    compareMode: "side", // flutter | side
    layout: "cards", // cards | table
    search: "",
    statusFilter: "all",
    issueFilter: "all",
    showEn: true,
    showKo: true,
    showZh: true,
    showFigma: true,
    keyFilterSet: null,
  };

  const els = {
    branchMeta: document.getElementById("branchMeta"),
    progressLabel: document.getElementById("progressLabel"),
    progressFill: document.getElementById("progressFill"),
    progressPills: document.getElementById("progressPills"),
    screenList: document.getElementById("screenList"),
    viewTitle: document.getElementById("viewTitle"),
    viewSubtitle: document.getElementById("viewSubtitle"),
    saveIndicator: document.getElementById("saveIndicator"),
    pendingEditBadge: document.getElementById("pendingEditBadge"),
    needsTranslateBadge: document.getElementById("needsTranslateBadge"),
    btnTranslatePending: document.getElementById("btnTranslatePending"),
    filtersBar: document.getElementById("filtersBar"),
    contentArea: document.getElementById("contentArea"),
    searchInput: document.getElementById("searchInput"),
    statusFilter: document.getElementById("statusFilter"),
    issueFilter: document.getElementById("issueFilter"),
    toggleEn: document.getElementById("toggleEn"),
    toggleKo: document.getElementById("toggleKo"),
    toggleZh: document.getElementById("toggleZh"),
    toggleFigma: document.getElementById("toggleFigma"),
    lightbox: document.getElementById("lightbox"),
    lightboxTitle: document.getElementById("lightboxTitle"),
    lightboxImg: document.getElementById("lightboxImg"),
    lightboxClose: document.getElementById("lightboxClose"),
  };

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function setSaveStatus(text, cls = "") {
    els.saveIndicator.textContent = text;
    els.saveIndicator.className = "save-indicator " + cls;
  }

  async function apiGet(url) {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  async function apiPost(url, body) {
    setSaveStatus("Saving…", "saving");
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) {
      setSaveStatus("Error", "");
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    setSaveStatus("Saved", "saved");
    return data;
  }

  async function loadData() {
    setSaveStatus("Loading…", "saving");
    state.data = await apiGet("/api/data");
    setSaveStatus("Synced", "saved");
    renderAll();
  }

  function getReview(key) {
    return (state.data?.reviewState?.reviews || {})[key] || {};
  }

  function hasProposedEdit(item, rev) {
    if (item.kind !== "arb") return Boolean(rev.en && rev.en !== item.en);
    return (
      (rev.en && rev.en !== item.en) ||
      (rev.ko && rev.ko !== item.ko) ||
      (rev.zh && rev.zh !== item.zh)
    );
  }

  function renderSidebar() {
    const inv = state.data.inventory;
    const reviews = state.data.reviewState.reviews || {};

    els.branchMeta.textContent = `${inv.generatedFromBranch} @ ${inv.generatedFromCommit}`;
    els.pendingEditBadge.textContent = String(state.data.pendingEditCount || 0);

    const needsTranslateCount = inv.items.filter((it) => {
      if (it.kind !== "arb") return false;
      const rev = reviews[it.key] || {};
      const enEdited = Boolean(rev.en && rev.en.trim() && rev.en.trim() !== it.en);
      return enEdited && (!rev.ko?.trim() || !rev.zh?.trim());
    }).length;
    if (els.needsTranslateBadge) {
      els.needsTranslateBadge.textContent = String(needsTranslateCount);
    }

    const total = inv.items.length;
    const counts = { approved: 0, needs_edit: 0, flagged: 0, remove: 0, pending: 0 };
    for (const it of inv.items) {
      const st = reviews[it.key]?.status || "pending";
      counts[st] = (counts[st] || 0) + 1;
    }
    const done = counts.approved + counts.remove;
    const pct = total ? Math.round((done / total) * 100) : 0;
    els.progressLabel.textContent = `${done} / ${total} (${pct}%)`;
    els.progressFill.style.width = `${pct}%`;
    els.progressPills.innerHTML = `
      <span>✓ ${counts.approved} ok</span>
      <span>✎ ${counts.needs_edit} edit</span>
      <span>⚑ ${counts.flagged} flag</span>
      <span>⚠ ${inv.stats.totalIssues} lint</span>
    `;

    els.screenList.innerHTML = inv.screens
      .map((sc) => {
        const scItems = inv.items.filter((i) => i.screenId === sc.id);
        const scDone = scItems.filter((i) => {
          const st = reviews[i.key]?.status;
          return st === "approved" || st === "remove";
        }).length;
        const active = state.mode === "screen" && state.activeScreenId === sc.id;
        return `
          <li class="screen-item ${active ? "active" : ""}" data-screen="${esc(sc.id)}">
            <span class="screen-item-title">${String(sc.order).padStart(2, "0")}. ${esc(sc.title)}</span>
            <span class="screen-badges">
              ${sc.issueCount ? `<span class="mini-pill warn" title="Lint findings">${sc.issueCount}</span>` : ""}
              <span class="mini-pill ${scDone === sc.itemCount && sc.itemCount > 0 ? "done" : ""}">${scDone}/${sc.itemCount}</span>
            </span>
          </li>
        `;
      })
      .join("");

    els.screenList.querySelectorAll(".screen-item").forEach((li) => {
      li.addEventListener("click", () => {
        state.mode = "screen";
        state.activeScreenId = li.dataset.screen;
        state.keyFilterSet = null;
        syncModeButtons();
        renderAll();
      });
    });
  }

  function syncModeButtons() {
    document.querySelectorAll(".mode-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.mode === state.mode);
    });
  }

  function filterItems(items) {
    const q = state.search.trim().toLowerCase();
    return items.filter((it) => {
      if (state.keyFilterSet && !state.keyFilterSet.has(it.key)) return false;
      const rev = getReview(it.key);
      const status = rev.status || "pending";
      if (state.statusFilter === "edited") {
        if (!hasProposedEdit(it, rev)) return false;
      } else if (state.statusFilter !== "all" && status !== state.statusFilter) {
        return false;
      }
      if (state.issueFilter === "any" && it.issues.length === 0) return false;
      if (state.issueFilter === "error" && !it.issues.some((x) => x.severity === "error")) return false;
      if (state.issueFilter === "warn" && !it.issues.some((x) => x.severity === "warn")) return false;
      if (state.issueFilter === "figma-mismatch" && !it.issues.some((x) => x.code === "figma-mismatch")) return false;
      if (state.issueFilter === "ko-zh" && !it.issues.some((x) => x.locale === "ko" || x.locale === "zh")) return false;

      if (q) {
        const hay = [
          it.key,
          it.en,
          it.ko,
          it.zh,
          it.figmaCopy,
          it.description,
          rev.en || "",
          rev.ko || "",
          rev.zh || "",
          rev.comment || "",
          ...(it.refs || []),
        ]
          .join("\n")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderVisualPanel(screen) {
    const captures = screen.captures || [];
    const idx = Math.min(state.activeCaptureIdx[screen.id] || 0, Math.max(0, captures.length - 1));
    const cap = captures[idx];

    const flutterPath =
      cap?.[state.formFactor]?.[state.theme] ||
      cap?.desktop?.[state.theme] ||
      cap?.mobile?.[state.theme] ||
      null;

    const figmaRel = screen.figmaImages?.[state.formFactor]?.[state.theme] || null;
    const activeFigmaUrl =
      state.formFactor === "desktop" ? screen.figmaDesktopUrl : screen.figmaMobileUrl;

    const extracted = screen.figmaExtractedTexts || [];

    return `
      <div class="visual-panel" data-screen-visual="${esc(screen.id)}">
        <div class="visual-toolbar">
          <div class="visual-tabs">
            ${
              captures.length
                ? captures
                    .map(
                      (c, i) =>
                        `<button class="cap-tab ${i === idx ? "active" : ""}" data-cap-idx="${i}">${esc(c.label)}</button>`
                    )
                    .join("")
                : `<span class="refs-inline">No Flutter capture scenario registered for this section yet</span>`
            }
          </div>
          <div class="visual-controls">
            <div class="view-toggle">
              <button class="seg-btn ${state.formFactor === "desktop" ? "active" : ""}" data-form="desktop">Desktop</button>
              <button class="seg-btn ${state.formFactor === "mobile" ? "active" : ""}" data-form="mobile">Mobile</button>
            </div>
            <div class="view-toggle">
              <button class="seg-btn ${state.theme === "dark" ? "active" : ""}" data-theme="dark">Dark</button>
              <button class="seg-btn ${state.theme === "light" ? "active" : ""}" data-theme="light">Light</button>
            </div>
            <div class="view-toggle">
              <button class="seg-btn ${state.compareMode === "side" ? "active" : ""}" data-compare="side">Flutter + Figma</button>
              <button class="seg-btn ${state.compareMode === "flutter" ? "active" : ""}" data-compare="flutter">Flutter only</button>
            </div>
          </div>
        </div>

        <div class="visual-grid ${state.compareMode === "flutter" ? "single" : ""}">
          <div class="visual-box">
            <div class="visual-box-head">
              <strong>Flutter Render (${esc(state.formFactor)} · ${esc(state.theme)})</strong>
              <span>${flutterPath ? esc(flutterPath.split("/").pop()) : "Not available for this form factor"}</span>
            </div>
            ${
              flutterPath
                ? `<div class="visual-img-wrap" data-zoom="/images/flutter/${esc(flutterPath)}" data-zoom-title="Flutter: ${esc(cap.label)} (${state.formFactor} ${state.theme})">
                     <img src="/images/flutter/${esc(flutterPath)}" alt="${esc(cap.label)}">
                   </div>`
                : `<div class="figma-dropzone" style="cursor:default">
                     <span>No ${esc(state.formFactor)} render for this capture.</span>
                     <span class="refs-inline">Switch Desktop/Mobile or run tool/pq_copy_review/refresh_captures.sh</span>
                   </div>`
            }
          </div>

          ${
            state.compareMode === "side"
              ? `
            <div class="visual-box">
              <div class="visual-box-head">
                <strong>Figma Reference (${esc(state.formFactor)} · ${esc(state.theme)})</strong>
                ${
                  activeFigmaUrl
                    ? `<a href="${esc(activeFigmaUrl)}" target="_blank" rel="noopener" style="color:var(--blue)">Open in Figma ↗</a>`
                    : `<span class="refs-inline">Not linked yet</span>`
                }
              </div>
              ${
                figmaRel
                  ? `<div class="visual-img-wrap" data-zoom="/images/figma/${esc(figmaRel)}" data-zoom-title="Figma: ${esc(screen.title)} (${state.formFactor} ${state.theme})">
                       <img src="/images/figma/${esc(figmaRel)}?t=${Date.now()}" alt="Figma reference">
                     </div>
                     <div style="display:flex;justify-content:flex-end">
                       <label class="btn btn-ghost btn-sm" style="cursor:pointer">
                         Replace Figma PNG
                         <input type="file" accept="image/*" class="figma-file-input" style="display:none">
                       </label>
                     </div>`
                  : `<div class="figma-dropzone" id="figmaDropzone">
                       <strong>Drop exported Figma PNG here</strong>
                       <span>or click to upload (${esc(state.formFactor)} · ${esc(state.theme)})</span>
                       <span class="refs-inline">Saves to .design-refs/pq-figma/${esc(screen.id)}-${esc(state.formFactor)}-${esc(state.theme)}.png</span>
                       <input type="file" accept="image/*" class="figma-file-input" style="display:none">
                     </div>`
              }
              <div class="figma-url-row">
                <input type="url" id="figmaDesktopInput" placeholder="Figma Desktop frame URL (?node-id=…)" value="${esc(screen.figmaDesktopUrl || "")}">
                <input type="url" id="figmaMobileInput" placeholder="Figma Mobile frame URL (?node-id=…)" value="${esc(screen.figmaMobileUrl || "")}">
                <button class="btn btn-sm" id="btnSaveFigmaUrls">Save URLs</button>
              </div>
            </div>
          `
              : ""
          }
        </div>

        ${
          extracted.length
            ? `<div class="figma-extracted-box">
                 <strong>Extracted Figma TEXT layers (${extracted.length})</strong>
                 <div class="figma-extracted-list">
                   ${extracted.map((t) => `<span class="figma-chip" title="${esc(t.name)}">${esc(t.text)}</span>`).join("")}
                 </div>
               </div>`
            : ""
        }
      </div>
    `;
  }

  function renderCopyCard(it) {
    const rev = getReview(it.key);
    const status = rev.status || "pending";
    const edited = hasProposedEdit(it, rev);
    const editable = it.kind === "arb";

    const quickFixCurly =
      editable && it.en.includes("’") && (!rev.en || rev.en.includes("’"))
        ? `<button class="quick-fix-btn" data-quickfix="apostrophe" data-key="${esc(it.key)}">Fix ’ → '</button>`
        : "";

    const enEditedNeedsCjk =
      editable &&
      Boolean(rev.en && rev.en.trim() && rev.en.trim() !== it.en) &&
      (!rev.ko?.trim() || !rev.zh?.trim());

    const translateBtn = editable
      ? `<button class="quick-fix-btn ${enEditedNeedsCjk ? "translate-highlight" : ""}" data-translate-key="${esc(it.key)}" title="Translate EN (proposed if edited, otherwise current) into Vizor-compliant KO &amp; ZH">✦ Translate EN → KO/ZH</button>`
      : "";

    return `
      <article class="copy-card status-${esc(status)}" data-key="${esc(it.key)}" data-screen="${esc(it.screenId)}">
        <div class="card-header">
          <div class="key-line">
            <span class="key-name" title="Click to copy key" data-copy="${esc(it.key)}">${esc(it.key)}</span>
            ${it.isSecurity ? `<span class="badge badge-sec">security</span>` : ""}
            ${it.isUnused ? `<span class="badge badge-unused">unused</span>` : ""}
            ${it.kind === "rust_error" ? `<span class="badge badge-rust">rust error</span>` : ""}
            ${it.kind === "dart_hardcoded" ? `<span class="badge badge-rust">dart hardcoded</span>` : ""}
            ${it.addedSinceMain && it.kind === "arb" ? `<span class="badge badge-new">bonsai branch</span>` : ""}
            ${edited ? `<span class="badge badge-edited">edited</span>` : ""}
            ${quickFixCurly}
            ${translateBtn}
          </div>
          <div class="status-pills">
            ${[
              ["approved", "✓ Approve"],
              ["needs_edit", "✎ Needs edit"],
              ["flagged", "⚑ Flag"],
              ["remove", "✕ Remove"],
              ["pending", "Reset"],
            ]
              .map(
                ([val, lbl]) =>
                  `<button class="status-pill ${status === val ? "active" : ""}" data-status="${val}">${lbl}</button>`
              )
              .join("")}
          </div>
        </div>

        <div class="card-desc">
          <span>${esc(it.description || "No @description")}</span>
          <span class="refs-inline">${
            it.refs.length
              ? esc(it.refs.slice(0, 3).join(" · ")) + (it.refs.length > 3 ? ` (+${it.refs.length - 3})` : "")
              : "No Dart references in lib/src/"
          }</span>
        </div>

        ${
          it.issues.length
            ? `<div class="issues-list">
                ${it.issues
                  .map(
                    (iss) => `
                    <div class="issue-row sev-${esc(iss.severity)}">
                      <span class="issue-code">[${esc(iss.code)}]</span>
                      <span>${esc(iss.message)}</span>
                    </div>`
                  )
                  .join("")}
              </div>`
            : ""
        }

        <div class="locales-grid">
          ${
            state.showEn
              ? `<div class="locale-box">
                   <div class="locale-box-head">
                     <span>ENGLISH (EN)</span>
                     <span>${it.en.length} chars</span>
                   </div>
                   <div class="locale-current">${esc(it.en)}</div>
                   <textarea
                     data-field="en"
                     placeholder="${editable ? "Proposed EN copy (leave blank to keep current)…" : "Suggested Rust/Dart wording (manual code edit)…"}"
                     class="${rev.en && rev.en !== it.en ? "has-edit" : ""}"
                   >${esc(rev.en || "")}</textarea>
                 </div>`
              : ""
          }
          ${
            state.showKo && editable
              ? `<div class="locale-box">
                   <div class="locale-box-head">
                     <span>KOREAN (KO)</span>
                     <span>${it.ko.length} chars</span>
                   </div>
                   <div class="locale-current">${esc(it.ko || "—")}</div>
                   <textarea
                     data-field="ko"
                     placeholder="Proposed KO copy…"
                     class="${rev.ko && rev.ko !== it.ko ? "has-edit" : ""}"
                   >${esc(rev.ko || "")}</textarea>
                 </div>`
              : ""
          }
          ${
            state.showZh && editable
              ? `<div class="locale-box">
                   <div class="locale-box-head">
                     <span>CHINESE (ZH)</span>
                     <span>${it.zh.length} chars</span>
                   </div>
                   <div class="locale-current">${esc(it.zh || "—")}</div>
                   <textarea
                     data-field="zh"
                     placeholder="Proposed ZH copy…"
                     class="${rev.zh && rev.zh !== it.zh ? "has-edit" : ""}"
                   >${esc(rev.zh || "")}</textarea>
                 </div>`
              : ""
          }
          ${
            state.showFigma && editable
              ? `<div class="locale-box">
                   <div class="locale-box-head">
                     <span>FIGMA COPY REF</span>
                     <span>${it.figmaCopy && it.figmaCopy.trim() !== it.en.trim() ? "DIFF" : it.figmaCopy ? "MATCH" : "—"}</span>
                   </div>
                   <textarea
                     data-field="figmaCopy"
                     placeholder="Paste Figma text layer copy here to diff against code…"
                   >${esc(it.figmaCopy || "")}</textarea>
                 </div>`
              : ""
          }
        </div>

        <div class="comment-row">
          <input type="text" data-field="comment" placeholder="Reviewer note / design rationale…" value="${esc(rev.comment || "")}">
        </div>
      </article>
    `;
  }

  function renderTableView(items) {
    return `
      <table class="copy-table">
        <thead>
          <tr>
            <th>Key</th>
            <th>Status</th>
            ${state.showEn ? "<th>EN</th>" : ""}
            ${state.showKo ? "<th>KO</th>" : ""}
            ${state.showZh ? "<th>ZH</th>" : ""}
            <th>Lint / Notes</th>
          </tr>
        </thead>
        <tbody>
          ${items
            .map((it) => {
              const rev = getReview(it.key);
              const st = rev.status || "pending";
              return `
                <tr data-key="${esc(it.key)}">
                  <td class="mono">${esc(it.key)}</td>
                  <td>
                    <select class="table-status-select" data-key="${esc(it.key)}" style="background:var(--surface-2);color:var(--text);border:1px solid var(--border);border-radius:6px;padding:3px 6px">
                      ${["pending", "approved", "needs_edit", "flagged", "remove"]
                        .map((o) => `<option value="${o}" ${st === o ? "selected" : ""}>${o}</option>`)
                        .join("")}
                    </select>
                  </td>
                  ${state.showEn ? `<td>${esc(rev.en || it.en)}</td>` : ""}
                  ${state.showKo ? `<td>${esc(rev.ko || it.ko)}</td>` : ""}
                  ${state.showZh ? `<td>${esc(rev.zh || it.zh)}</td>` : ""}
                  <td>${it.issues.map((x) => `[${esc(x.code)}]`).join(" ")}${rev.comment ? ` · ${esc(rev.comment)}` : ""}</td>
                </tr>`;
            })
            .join("")}
        </tbody>
      </table>
    `;
  }

  function renderConsistencyView() {
    const inv = state.data.inventory;
    els.filtersBar.classList.add("hidden");
    els.viewTitle.textContent = "Consistency & Glossary Audit";
    els.viewSubtitle.textContent = "Cross-codebase terminology variants (EN / KO / ZH / Rust) and missing glossary.yaml entries.";

    els.contentArea.innerHTML = `
      <div class="panel">
        <h3>Terminology &amp; Style Matrix</h3>
        <p>Click any count pill to filter directly to those keys in <strong>All Strings</strong>.</p>
        <div class="term-grid">
          ${inv.terminology
            .map(
              (cat) => `
              <div class="term-card">
                <h4>${esc(cat.category)}</h4>
                ${cat.variants
                  .map(
                    (v) => `
                    <div class="term-row">
                      <span>${esc(v.label)}</span>
                      <button class="term-count-btn" data-term-keys="${esc(JSON.stringify(v.keys))}">${v.keys.length}</button>
                    </div>`
                  )
                  .join("")}
              </div>`
            )
            .join("")}
        </div>
      </div>

      <div class="panel">
        <h3>Glossary Gaps (<code>lib/l10n/glossary.yaml</code>)</h3>
        <p>Adding these terms to <code>glossary.yaml</code> lets Vizor's <code>test/l10n/l10n_gates_test.dart</code> automatically enforce consistent PQ / Bonsai terminology across EN, KO, and ZH.</p>
        <table class="copy-table">
          <thead>
            <tr><th>Term</th><th>In glossary.yaml?</th><th>Recommendation</th></tr>
          </thead>
          <tbody>
            ${inv.glossaryGaps
              .map(
                (g) => `
                <tr>
                  <td><strong>${esc(g.term)}</strong></td>
                  <td>${g.present ? `<span class="badge badge-edited">Present</span>` : `<span class="badge badge-sec">Missing</span>`}</td>
                  <td>${esc(g.recommendation)}</td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;

    els.contentArea.querySelectorAll(".term-count-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const keys = JSON.parse(btn.dataset.termKeys || "[]");
        if (!keys.length) return;
        state.mode = "all";
        state.keyFilterSet = new Set(keys);
        state.statusFilter = "all";
        state.issueFilter = "all";
        state.search = "";
        els.searchInput.value = "";
        els.statusFilter.value = "all";
        els.issueFilter.value = "all";
        syncModeButtons();
        renderAll();
      });
    });
  }

  function colorizeDiff(diffText) {
    if (!diffText) return "No ARB edits pending yet. Edit any EN / KO / ZH field in a card to see the live diff here.";
    return diffText
      .split("\n")
      .map((line) => {
        if (line.startsWith("+") && !line.startsWith("+++")) return `<span class="diff-add">${esc(line)}</span>`;
        if (line.startsWith("-") && !line.startsWith("---")) return `<span class="diff-del">${esc(line)}</span>`;
        if (line.startsWith("@@")) return `<span class="diff-hunk">${esc(line)}</span>`;
        return esc(line);
      })
      .join("\n");
  }

  function renderExportView() {
    const inv = state.data.inventory;
    els.filtersBar.classList.add("hidden");
    els.viewTitle.textContent = "Export, Figma Sync & Apply to Vizor";
    els.viewSubtitle.textContent = "Download review reports, pull Figma frames/TEXT layers, or apply approved ARB edits back to lib/l10n/.";

    els.contentArea.innerHTML = `
      <div class="panel">
        <h3>Export Review Artifacts</h3>
        <p>All review state is saved locally to gitignored <code>copy-review.json</code>. Export any format below for team sharing or PR discussion.</p>
        <div class="export-actions">
          <a class="btn btn-primary" href="/api/export?format=markdown&download=1">Download Markdown (.md)</a>
          <a class="btn" href="/api/export?format=csv&download=1">Download CSV (.csv)</a>
          <a class="btn" href="/api/export?format=json&download=1">Download JSON (.json)</a>
          <a class="btn" href="/api/export?format=diff&download=1">Download ARB Patch (.patch)</a>
        </div>
      </div>

      <div class="panel">
        <h3>Sync Figma Frames &amp; Text Layers</h3>
        <p>Link Figma frame URLs (with <code>?node-id=...</code>) on any screen card, then sync via the official Figma REST API. Your token is used only for this request and never written to disk.</p>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <input type="password" id="figmaTokenInput" placeholder="${inv.figmaTokenConfigured ? "FIGMA_TOKEN detected in environment (optional override)" : "Paste Figma personal access token (figd_…)"}" style="flex:1;min-width:260px;background:var(--surface-2);border:1px solid var(--border);color:var(--text);padding:7px 10px;border-radius:7px;font-family:var(--mono);font-size:12px">
          <button class="btn btn-primary" id="btnSyncFigma">Sync Figma Now</button>
        </div>
        <pre class="code-block" id="figmaSyncOutput" style="margin-top:10px;display:none"></pre>
      </div>

      <div class="panel">
        <h3>Live ARB Unified Diff Preview (${state.data.pendingEditCount || 0} pending changes)</h3>
        <pre class="code-block">${colorizeDiff(state.data.pendingDiff || "")}</pre>
      </div>

      <div class="panel">
        <h3>Apply Approved Edits Back to Repo</h3>
        <pre class="code-block"># 1. Dry-run preview of all edits in copy-review.json
python3 tool/pq_copy_review/apply_edits.py --dry-run

# 2. Apply edits to app_en.arb, source/app_ko.arb, app_zh.arb AND run tool/l10n/generate.dart
python3 tool/pq_copy_review/apply_edits.py --apply --generate

# (Optional) Also delete unused keys you marked 'Remove':
python3 tool/pq_copy_review/apply_edits.py --apply --delete-unused --generate

# 3. Re-capture all Desktop &amp; Mobile screenshots with your updated copy:
tool/pq_copy_review/refresh_captures.sh</pre>
      </div>
    `;

    document.getElementById("btnSyncFigma").addEventListener("click", async () => {
      const token = document.getElementById("figmaTokenInput").value.trim();
      const out = document.getElementById("figmaSyncOutput");
      out.style.display = "block";
      out.textContent = "Syncing with Figma API…";
      try {
        const res = await apiPost("/api/figma/sync", { token });
        out.textContent = JSON.stringify(res.result, null, 2);
        await loadData();
      } catch (err) {
        out.textContent = `Error: ${err.message}`;
      }
    });
  }

  function bindCardEvents() {
    // Copy key name on click
    els.contentArea.querySelectorAll(".key-name").forEach((el) => {
      el.addEventListener("click", () => {
        navigator.clipboard?.writeText(el.dataset.copy);
        setSaveStatus(`Copied ${el.dataset.copy}`, "saved");
      });
    });

    // Status pills
    els.contentArea.querySelectorAll(".copy-card").forEach((card) => {
      const key = card.dataset.key;
      const screenId = card.dataset.screen;

      const saveCard = async (extra = {}) => {
        const payload = { key, screenId, ...extra };
        card.querySelectorAll("[data-field]").forEach((inp) => {
          payload[inp.dataset.field] = inp.value;
        });
        const res = await apiPost("/api/review", payload);
        state.data.reviewState.reviews[key] = res.entry;
        state.data.pendingDiff = res.pendingDiff;
        state.data.pendingEditCount = res.pendingEditCount;
        if ("figmaCopy" in payload) {
          const item = state.data.inventory.items.find((x) => x.key === key);
          if (item) item.figmaCopy = payload.figmaCopy;
        }
        renderSidebar();
      };

      card.querySelectorAll(".status-pill").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const newStatus = btn.dataset.status;
          await saveCard({ status: newStatus });
          renderAll();
        });
      });

      let timer = null;
      card.querySelectorAll("[data-field]").forEach((inp) => {
        inp.addEventListener("input", () => {
          if (inp.tagName === "TEXTAREA") {
            const orig = state.data.inventory.items.find((x) => x.key === key)?.[inp.dataset.field] || "";
            inp.classList.toggle("has-edit", Boolean(inp.value) && inp.value !== orig);
          }
          clearTimeout(timer);
          timer = setTimeout(() => saveCard(), 350);
        });
      });
    });

    // Quick-fix buttons
    els.contentArea.querySelectorAll("[data-quickfix='apostrophe']").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const key = btn.dataset.key;
        const item = state.data.inventory.items.find((x) => x.key === key);
        if (!item) return;
        const fixed = item.en.replaceAll("’", "'");
        const res = await apiPost("/api/review", { key, en: fixed, status: "needs_edit" });
        state.data.reviewState.reviews[key] = res.entry;
        state.data.pendingDiff = res.pendingDiff;
        state.data.pendingEditCount = res.pendingEditCount;
        renderAll();
      });
    });

    // Per-card Translate EN -> KO/ZH
    els.contentArea.querySelectorAll("[data-translate-key]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const key = btn.dataset.translateKey;
        const origLabel = btn.textContent;
        btn.disabled = true;
        btn.textContent = "Translating…";
        try {
          setSaveStatus(`Translating ${key}…`, "saving");
          const res = await apiPost("/api/translate", { keys: [key], overwrite: true });
          await loadData();
          setSaveStatus(`Translated (${res.backend || "ok"})`, "saved");
        } catch (err) {
          btn.disabled = false;
          btn.textContent = origLabel;
          setSaveStatus(`Translate failed: ${err.message}`, "");
        }
      });
    });

    // Table status selects
    els.contentArea.querySelectorAll(".table-status-select").forEach((sel) => {
      sel.addEventListener("change", async () => {
        const key = sel.dataset.key;
        const res = await apiPost("/api/review", { key, status: sel.value });
        state.data.reviewState.reviews[key] = res.entry;
        renderSidebar();
      });
    });

    // Visual panel controls
    const vp = els.contentArea.querySelector(".visual-panel");
    if (vp) {
      const screenId = vp.dataset.screenVisual;
      vp.querySelectorAll("[data-cap-idx]").forEach((b) => {
        b.addEventListener("click", () => {
          state.activeCaptureIdx[screenId] = Number(b.dataset.capIdx);
          renderAll();
        });
      });
      vp.querySelectorAll("[data-form]").forEach((b) => {
        b.addEventListener("click", () => {
          state.formFactor = b.dataset.form;
          renderAll();
        });
      });
      vp.querySelectorAll("[data-theme]").forEach((b) => {
        b.addEventListener("click", () => {
          state.theme = b.dataset.theme;
          renderAll();
        });
      });
      vp.querySelectorAll("[data-compare]").forEach((b) => {
        b.addEventListener("click", () => {
          state.compareMode = b.dataset.compare;
          renderAll();
        });
      });
      vp.querySelectorAll("[data-zoom]").forEach((el) => {
        el.addEventListener("click", () => {
          els.lightboxImg.src = el.dataset.zoom;
          els.lightboxTitle.textContent = el.dataset.zoomTitle || "";
          els.lightbox.classList.remove("hidden");
        });
      });

      const handleUpload = (file) => {
        if (!file) return;
        const reader = new FileReader();
        reader.onload = async () => {
          await apiPost("/api/figma/upload", {
            screenId,
            form: state.formFactor,
            theme: state.theme,
            dataUrl: reader.result,
          });
          await loadData();
        };
        reader.readAsDataURL(file);
      };

      const dropzone = vp.querySelector("#figmaDropzone");
      if (dropzone) {
        dropzone.addEventListener("click", () => dropzone.querySelector(".figma-file-input").click());
        dropzone.addEventListener("dragover", (e) => {
          e.preventDefault();
          dropzone.classList.add("dragover");
        });
        dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
        dropzone.addEventListener("drop", (e) => {
          e.preventDefault();
          dropzone.classList.remove("dragover");
          handleUpload(e.dataTransfer.files?.[0]);
        });
      }
      vp.querySelectorAll(".figma-file-input").forEach((inp) => {
        inp.addEventListener("change", () => handleUpload(inp.files?.[0]));
      });

      const btnSaveUrls = vp.querySelector("#btnSaveFigmaUrls");
      if (btnSaveUrls) {
        btnSaveUrls.addEventListener("click", async () => {
          await apiPost("/api/figma/screen", {
            screenId,
            figmaDesktopUrl: vp.querySelector("#figmaDesktopInput").value.trim(),
            figmaMobileUrl: vp.querySelector("#figmaMobileInput").value.trim(),
          });
          await loadData();
        });
      }
    }
  }

  function renderAll() {
    if (!state.data) return;
    renderSidebar();

    if (state.mode === "consistency") {
      renderConsistencyView();
      return;
    }
    if (state.mode === "export") {
      renderExportView();
      return;
    }

    els.filtersBar.classList.remove("hidden");
    const inv = state.data.inventory;
    let baseItems = inv.items;
    let visualHtml = "";

    if (state.mode === "screen") {
      const screen = inv.screens.find((s) => s.id === state.activeScreenId) || inv.screens[0];
      state.activeScreenId = screen.id;
      els.viewTitle.textContent = `${String(screen.order).padStart(2, "0")}. ${screen.title}`;
      els.viewSubtitle.textContent = screen.subtitle;
      baseItems = inv.items.filter((it) => it.screenId === screen.id);
      if (screen.captures.length > 0 || screen.id !== "rust_and_hardcoded") {
        visualHtml = renderVisualPanel(screen);
      }
    } else {
      els.viewTitle.textContent = state.keyFilterSet
        ? `Filtered Strings (${state.keyFilterSet.size} selected)`
        : `All Post-quantum / Bonsai Strings (${inv.items.length})`;
      els.viewSubtitle.textContent = state.keyFilterSet
        ? "Filtered from Consistency & Glossary matrix. Click 'All Strings' or clear filter to reset."
        : "Every ARB key, unused leftover, hardcoded Dart message, and Rust error related to PQ / Bonsai.";
    }

    const filtered = filterItems(baseItems);
    const filterBanner = state.keyFilterSet
      ? `<div style="display:flex;justify-content:space-between;align-items:center;background:var(--blue-soft);border:1px solid var(--blue);border-radius:8px;padding:8px 12px;font-size:12.5px">
           <span>Showing ${filtered.length} keys from terminology filter</span>
           <button class="btn btn-sm" id="btnClearTermFilter">Clear filter</button>
         </div>`
      : "";

    const bodyHtml =
      filtered.length === 0
        ? `<div class="empty-state">No copy entries match the current filters.</div>`
        : state.layout === "table"
        ? renderTableView(filtered)
        : `<div class="cards-list">${filtered.map(renderCopyCard).join("")}</div>`;

    els.contentArea.innerHTML = visualHtml + filterBanner + bodyHtml;
    const clearBtn = document.getElementById("btnClearTermFilter");
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        state.keyFilterSet = null;
        renderAll();
      });
    }
    bindCardEvents();
  }

  // Global event listeners
  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.mode = btn.dataset.mode;
      if (state.mode !== "all") state.keyFilterSet = null;
      syncModeButtons();
      renderAll();
    });
  });

  document.querySelectorAll("[data-layout]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.layout = btn.dataset.layout;
      document.querySelectorAll("[data-layout]").forEach((b) => b.classList.toggle("active", b === btn));
      renderAll();
    });
  });

  els.searchInput.addEventListener("input", (e) => {
    state.search = e.target.value;
    renderAll();
  });
  els.statusFilter.addEventListener("change", (e) => {
    state.statusFilter = e.target.value;
    renderAll();
  });
  els.issueFilter.addEventListener("change", (e) => {
    state.issueFilter = e.target.value;
    renderAll();
  });
  els.toggleEn.addEventListener("change", (e) => {
    state.showEn = e.target.checked;
    renderAll();
  });
  els.toggleKo.addEventListener("change", (e) => {
    state.showKo = e.target.checked;
    renderAll();
  });
  els.toggleZh.addEventListener("change", (e) => {
    state.showZh = e.target.checked;
    renderAll();
  });
  els.toggleFigma.addEventListener("change", (e) => {
    state.showFigma = e.target.checked;
    renderAll();
  });

  document.getElementById("btnReload").addEventListener("click", loadData);
  if (els.btnTranslatePending) {
    els.btnTranslatePending.addEventListener("click", async () => {
      const btn = els.btnTranslatePending;
      btn.disabled = true;
      setSaveStatus("Translating EN edits → KO/ZH…", "saving");
      try {
        const res = await apiPost("/api/translate", { overwrite: false });
        const count = Object.keys(res.translated || {}).length;
        await loadData();
        setSaveStatus(
          count ? `Translated ${count} key(s) via ${res.backend}` : (res.skipped || "Nothing to translate"),
          "saved"
        );
      } catch (err) {
        setSaveStatus(`Translate failed: ${err.message}`, "");
      } finally {
        btn.disabled = false;
      }
    });
  }
  document.getElementById("btnJumpExport").addEventListener("click", () => {
    state.mode = "export";
    syncModeButtons();
    renderAll();
  });

  document.getElementById("btnApproveVisible").addEventListener("click", async () => {
    const inv = state.data.inventory;
    const base =
      state.mode === "screen"
        ? inv.items.filter((i) => i.screenId === state.activeScreenId)
        : inv.items;
    const visibleKeys = filterItems(base).map((i) => i.key);
    if (!visibleKeys.length) return;
    await apiPost("/api/review/bulk", { keys: visibleKeys, status: "approved" });
    await loadData();
  });

  els.lightboxClose.addEventListener("click", () => els.lightbox.classList.add("hidden"));
  els.lightbox.addEventListener("click", (e) => {
    if (e.target === els.lightbox) els.lightbox.classList.add("hidden");
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") els.lightbox.classList.add("hidden");
  });

  loadData().catch((err) => {
    els.contentArea.innerHTML = `<div class="empty-state">Failed to load data: ${esc(err.message)}</div>`;
  });
})();
