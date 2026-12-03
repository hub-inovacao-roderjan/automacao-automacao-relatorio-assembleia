(() => {
  const root = document.querySelector("[data-assembly-reports]");
  if (!root) return;
  const find = name => root.querySelector("[data-" + name + "]");
  const list = find("list");
  const search = find("search");
  const body = find("meetings-body");
  const size = find("page-size");
  const previous = find("previous");
  const next = find("next");
  const dialog = find("extraction");
  const extractionForm = find("extraction-form");
  const review = find("review");
  const participantTabs = [...review.querySelectorAll("[data-participant-tab]")];
  const participantPanels = [...review.querySelectorAll("[data-participant-panel]")];
  const participantSearch = find("participant-search");
  const selectedCount = find("selected-count");
  const clearSelection = find("clear-selection");
  const deleteSelected = find("delete-selected");
  const selectAll = find("select-all");
  const [catalogEntries, zoomEntries] = participantPanels.map(panel => panel.querySelector("[data-entries]"));
  const participantOrder = new Intl.Collator("pt-BR", {sensitivity: "base", numeric: true});
  const frame = find("pdf-frame");
  const companyName = review.elements.header_name;
  const companyOptions = find("company-options");
  const addressStatus = find("address-status");
  let companySearch;
  let addressLookup;
  let searchTimer;
  let activeOption = -1;
  let baseJobId;
  let linkedCompany = null;
  const catalogNames = {systemar: "Systemar", almah: "Almah"};
  let companyChange;
  let applyingSelection = false;
  let manualRequired = false;
  const dateFormat = new Intl.DateTimeFormat("pt-BR", {
    timeZone: "America/Sao_Paulo", dateStyle: "short", timeStyle: "short",
  });
  let page = 1;
  let revision = "";
  let listRequest;
  let debounce;
  let selection;
  let jobId;
  let extracting = false;
  let exporting = false;
  let previewUrl;
  let participantEnterTarget;
  let participantFieldId = 0;
  let draggedParticipantRow;
  let participantDropTarget;
  const entrySuggestionTimers = new Map();
  const entrySuggestionRequests = new Map();

  async function request(url, {payload, signal} = {}) {
    const options = {cache: "no-store", signal};
    if (payload) {
      options.method = "POST";
      options.headers = {"Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest"};
      options.body = JSON.stringify(payload);
    }
    const response = await fetch(url, options);
    if (response.redirected) throw new Error("A sessão expirou. Entre novamente no Portal Hub.");
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw Object.assign(new Error(error.message || "Não foi possível concluir a operação."), {
        status: response.status, code: error.code,
      });
    }
    return response;
  }

  function wait(signal) {
    return new Promise(resolve => {
      const done = () => {
        clearTimeout(timer);
        signal?.removeEventListener("abort", done);
        resolve();
      };
      const timer = setTimeout(done, 1500);
      signal?.addEventListener("abort", done, {once: true});
    });
  }

  function setListState(message, retry = false) {
    find("list-state").hidden = !message;
    find("list-message").textContent = message;
    find("list-retry").hidden = !retry;
  }

  function renderSkeleton() {
    const rows = Array.from({length: 8}, () => {
      const row = document.createElement("tr");
      row.className = "assembly-skeleton";
      row.setAttribute("aria-hidden", "true");
      for (let column = 0; column < 4; column++) {
        row.insertCell().append(document.createElement("span"));
      }
      return row;
    });
    body.replaceChildren(...rows);
  }

  function renderRow(meeting) {
    const row = document.createElement("tr");
    row.className = "assembly-meeting";
    const values = [meeting.topic, dateFormat.format(new Date(meeting.start_time)),
      meeting.meeting_id, meeting.host];
    values.forEach((value, index) => {
      const cell = row.insertCell();
      const text = document.createElement("span");
      text.className = "assembly-cell-text";
      text.textContent = value || "—";
      if (value && (index === 0 || index === 3)) {
        text.addEventListener("pointerenter", () => {
          text.title = text.scrollWidth > text.clientWidth ? value : "";
        });
      }
      cell.append(text);
    });
    row.tabIndex = 0;
    row.setAttribute("aria-description", "Pressione Enter para extrair a lista de presença.");
    row.addEventListener("dblclick", () => selectMeeting(meeting, row));
    row.addEventListener("keydown", event => {
      if (event.key === "Enter" && !event.repeat) {
        event.preventDefault();
        selectMeeting(meeting, row);
      }
    });
    return row;
  }

  async function loadMeetings(target = 1) {
    clearTimeout(debounce);
    listRequest?.abort();
    const controller = new AbortController();
    listRequest = controller;
    const {signal} = controller;
    const timeout = setTimeout(() => controller.abort("timeout"), 180000);
    const filters = Object.fromEntries(new FormData(search));
    const query = new URLSearchParams({...filters, page: target, page_size: size.value});
    if (target !== 1 && revision) query.set("revision", revision);

    previous.disabled = next.disabled = true;
    find("meeting-scroll").setAttribute("aria-busy", "true");
    find("page-loading").hidden = false;
    setListState("");
    if (!body.rows.length) renderSkeleton();
    try {
      let response;
      do {
        response = await request(root.dataset.meetings + "?" + query, {signal});
        if (response.status === 202) {
          const partial = await response.json();
          if (!signal.aborted && partial.meetings?.length && body.querySelector(".assembly-skeleton")) {
            body.replaceChildren(...partial.meetings.map(renderRow));
          }
          await wait(signal);
        }
      } while (response.status === 202 && !signal.aborted);
      if (signal.aborted) return;
      const result = await response.json();
      if (signal.aborted) return;
      page = result.page;
      revision = result.revision;
      const email = search.elements.email;
      const selected = filters.email;
      const options = new Set(result.emails || []);
      if (selected) options.add(selected);
      email.replaceChildren(new Option("Todos os e-mails", "", true),
        ...Array.from(options, value => new Option(value, value)));
      email.value = selected;
      email.title = selected;
      body.replaceChildren(...result.meetings.map(renderRow));
      find("meeting-scroll").scrollTop = 0;
      previous.disabled = !result.has_previous;
      next.disabled = !result.has_next;
      find("page-info").textContent = result.total
        ? `Página ${page} de ${result.pages} · ${result.total} reuniões` : "";
      if (!result.total) setListState(Object.values(filters).some(value => value.trim())
        ? "Nenhuma reunião corresponde aos filtros." : "Nenhuma reunião disponível.");
    } catch (error) {
      if (signal.aborted) return;
      if (error.status === 409 && target !== 1) {
        loadMeetings();
        return;
      }
      body.replaceChildren();
      find("page-info").textContent = "";
      setListState(error.message, true);
    } finally {
      clearTimeout(timeout);
      if (listRequest === controller) {
        find("meeting-scroll").setAttribute("aria-busy", "false");
        find("page-loading").hidden = true;
        if (signal.reason === "timeout") {
          body.replaceChildren();
          find("page-info").textContent = "";
          setListState("A atualização está demorando. Tente novamente em instantes.", true);
        }
      }
    }
  }

  search.addEventListener("submit", event => { event.preventDefault(); loadMeetings(); });
  search.addEventListener("input", event => {
    listRequest?.abort();
    clearTimeout(debounce);
    previous.disabled = next.disabled = true;
    if (event.target.type === "date" || event.target === search.elements.email) loadMeetings();
    else debounce = setTimeout(loadMeetings, 350);
  });
  search.addEventListener("reset", () => setTimeout(loadMeetings, 0));
  size.addEventListener("change", () => loadMeetings());
  previous.addEventListener("click", () => loadMeetings(page - 1));
  next.addEventListener("click", () => loadMeetings(page + 1));
  find("list-retry").addEventListener("click", () => loadMeetings());

  function clearPdfPreview() {
    frame.hidden = true;
    frame.removeAttribute("src");
    find("preview-message").hidden = false;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }

  function selectMeeting(meeting, row) {
    if (dialog.open || extracting) return;
    selection = {meeting, row};
    extractionForm.reset();
    find("selected-topic").textContent = meeting.topic;
    dialog.showModal();
    extract();
  }

  function renderEntries(result) {
    clearEntrySuggestions();
    clearParticipantDrag();
    catalogEntries.replaceChildren();
    zoomEntries.replaceChildren();
    const sorted = [...result.entries].sort((left, right) =>
      participantOrder.compare(left.name, right.name) || participantOrder.compare(left.unit, right.unit));
    for (const entry of sorted) {
      if (entry.source !== "zoom") insertParticipantRow(catalogEntries, entry);
      if (entry.source !== "catalog") insertParticipantRow(zoomEntries, entry);
    }
    selectParticipantTab(catalogEntries.rows.length || !zoomEntries.rows.length ? "catalog" : "zoom");
    updateParticipantRows();
  }

  function selectParticipantTab(source) {
    for (const tab of participantTabs) {
      const selected = tab.dataset.participantTab === source;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
    }
    for (const panel of participantPanels) panel.hidden = panel.dataset.participantPanel !== source;
    filterParticipantRows();
  }

  function normalizeParticipantText(value) {
    return value.trim().replace(/\s+/g, " ").normalize("NFD")
      .replace(/\p{M}/gu, "").toLocaleLowerCase("pt-BR");
  }

  function filterParticipantRows() {
    const query = normalizeParticipantText(participantSearch.value);
    let totalMatches = 0;
    for (const [index, panel] of participantPanels.entries()) {
      const rows = panel.querySelector("[data-entries]").rows;
      let matches = 0;
      for (const row of rows) {
        row.hidden = Boolean(query) && ![...row.querySelectorAll('input[name="name"], input[name="unit"]')].some(input =>
          normalizeParticipantText(input.value).includes(query));
        if (!row.hidden) matches += 1;
      }
      participantTabs[index].querySelector("[data-entry-count]").textContent = `(${matches})`;
      panel.querySelector("[data-empty-filter]").hidden = !rows.length || matches > 0;
      totalMatches += matches;
    }
    const status = find("review-status");
    if (query) {
      status.textContent = `Resultados da busca: ${totalMatches}.`;
    } else {
      status.textContent = totalMatches
        ? `${totalMatches} linha(s) para revisão.`
        : "Nenhuma linha para o PDF. Adicione uma linha para continuar.";
    }
    updateParticipantSelection();
  }

  function getActiveParticipantPanel() {
    return participantPanels.find(panel => !panel.hidden);
  }

  function getActiveParticipantCheckboxes() {
    return [...getActiveParticipantPanel().querySelectorAll("[data-select-participant]")];
  }

  function getVisibleParticipantCheckboxes(checkboxes) {
    return checkboxes.filter(checkbox => !checkbox.closest("tr").hidden);
  }

  function updateParticipantSelection() {
    const checkboxes = getActiveParticipantCheckboxes();
    const visible = getVisibleParticipantCheckboxes(checkboxes);
    const count = checkboxes.filter(checkbox => checkbox.checked).length;
    const visibleCount = visible.filter(checkbox => checkbox.checked).length;
    const allVisibleSelected = visibleCount > 0 && visibleCount === visible.length;
    const headerCheckbox = getActiveParticipantPanel().querySelector("[data-select-visible]");
    headerCheckbox.checked = allVisibleSelected;
    headerCheckbox.indeterminate = visibleCount > 0 && !allVisibleSelected;
    headerCheckbox.disabled = visible.length === 0;
    selectedCount.textContent = `Selecionados (${count})`;
    clearSelection.disabled = count === 0;
    deleteSelected.disabled = count === 0;
    selectAll.disabled = visible.length === 0;
    selectAll.textContent = allVisibleSelected ? "Desmarcar tudo" : "Selecionar tudo";
  }

  participantSearch.addEventListener("input", filterParticipantRows);
  review.addEventListener("change", event => {
    if (event.target.matches("[data-select-visible]")) {
      setVisibleParticipantSelection(event.target.checked);
    } else if (event.target.matches("[data-select-participant]")) {
      updateParticipantSelection();
    }
  });
  clearSelection.addEventListener("click", () => {
    for (const checkbox of getActiveParticipantCheckboxes()) checkbox.checked = false;
    updateParticipantSelection();
    (selectAll.disabled ? participantSearch : selectAll).focus();
  });
  deleteSelected.addEventListener("click", () => {
    const selected = getActiveParticipantCheckboxes().filter(checkbox => checkbox.checked);
    if (!selected.length) return;
    const panel = selected[0].closest("[data-participant-panel]");
    for (const checkbox of selected) removeParticipantRow(checkbox.closest("tr"));
    updateParticipantRows();
    const addFirst = panel.querySelector("[data-add-first-entry]");
    (addFirst.hidden ? participantSearch : addFirst).focus();
    find("review-status").textContent = selected.length === 1
      ? "1 linha excluída da revisão."
      : `${selected.length} linhas excluídas da revisão.`;
  });
  function setVisibleParticipantSelection(checked) {
    for (const checkbox of getVisibleParticipantCheckboxes(getActiveParticipantCheckboxes())) {
      checkbox.checked = checked;
    }
    updateParticipantSelection();
  }

  selectAll.addEventListener("click", () => {
    const headerCheckbox = getActiveParticipantPanel().querySelector("[data-select-visible]");
    setVisibleParticipantSelection(!headerCheckbox.checked);
  });

  for (const [index, tab] of participantTabs.entries()) {
    tab.addEventListener("click", () => selectParticipantTab(tab.dataset.participantTab));
    tab.addEventListener("keydown", event => {
      const target = {
        ArrowLeft: participantTabs.at(index - 1),
        ArrowRight: participantTabs[(index + 1) % participantTabs.length],
        Home: participantTabs[0],
        End: participantTabs.at(-1),
      }[event.key];
      if (!target) return;
      event.preventDefault();
      target.click();
      target.focus();
    });
  }

  function insertParticipantRow(entries, entry, index = -1) {
    const row = entries.insertRow(index);
    const fieldId = ++participantFieldId;
    const selectCell = row.insertCell();
    selectCell.className = "assembly-participant-select";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.dataset.selectParticipant = "";
    const checkboxLabel = document.createElement("label");
    checkboxLabel.className = "assembly-checkbox";
    const checkboxMark = document.createElement("span");
    checkboxMark.setAttribute("aria-hidden", "true");
    checkboxLabel.append(checkbox, checkboxMark);
    selectCell.append(checkboxLabel);

    for (const [name, label, maxLength] of [["name", "Nome", 150], ["unit", "Unidade", 24]]) {
      const input = document.createElement("input");
      const suggestions = document.createElement("datalist");
      suggestions.id = `assembly-${name}-suggestions-${fieldId}`;
      input.name = name;
      input.value = entry[name];
      input.required = name === "name";
      input.maxLength = maxLength;
      input.autocomplete = "off";
      input.setAttribute("list", suggestions.id);
      input.setAttribute("aria-label", label + " do participante");
      input.addEventListener("input", () => searchEntrySuggestions(input, name));
      row.insertCell().append(input, suggestions);
    }
    const nameInput = row.querySelector('[name="name"]');
    const labelCheckbox = () => {
      const name = nameInput.value.trim();
      checkbox.setAttribute("aria-label", name ? `Selecionar ${name}` : "Selecionar linha");
    };
    nameInput.addEventListener("input", labelCheckbox);
    labelCheckbox();

    const reorderCell = row.insertCell();
    reorderCell.className = "assembly-participant-reorder";
    const moveButton = createParticipantAction("move", "", "Mover linha com o mouse ou com as setas para cima e para baixo");
    moveButton.draggable = true;
    reorderCell.append(moveButton);

    const actions = row.insertCell();
    actions.className = "assembly-participant-actions";
    const controls = document.createElement("div");
    controls.append(
      createParticipantAction("add", "+", "Adicionar linha abaixo"),
      createParticipantAction("remove", "×", "Remover linha"),
    );
    actions.append(controls);
    return row;
  }

  function createParticipantAction(action, symbol, label) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "mini-button light";
    button.dataset.rowAction = action;
    button.textContent = symbol;
    button.title = label;
    button.setAttribute("aria-label", label);
    return button;
  }

  function updateParticipantRows() {
    filterParticipantRows();
    for (const panel of participantPanels) {
      const count = panel.querySelector("[data-entries]").rows.length;
      panel.querySelector("[data-add-first-entry]").hidden = count > 0;
      panel.querySelector("[data-empty-entries]").hidden = count > 0;
    }
    const count = catalogEntries.rows.length + zoomEntries.rows.length;
    review.querySelectorAll('[value="pdf"], [value="previewPdf"]').forEach(button => {
      button.disabled = count === 0;
    });
    clearPdfPreview();
  }

  function addParticipantRow(entries, index = -1) {
    participantSearch.value = "";
    const row = insertParticipantRow(entries, {name: "", unit: "", source: "manual"}, index);
    updateParticipantRows();
    row.querySelector('[name="name"]').focus();
  }

  for (const panel of participantPanels) {
    const entries = panel.querySelector("[data-entries]");
    panel.querySelector("[data-add-first-entry]").addEventListener("click", () => addParticipantRow(entries));
  }
  review.addEventListener("click", event => {
    const button = event.target.closest("button[data-row-action]");
    if (!button || button.dataset.rowAction === "move") return;
    const row = button.closest("tr");
    const entries = row.parentElement;
    if (button.dataset.rowAction === "add") {
      addParticipantRow(entries, row.sectionRowIndex + 1);
      return;
    }
    const adjacentRow = visibleSibling(row, true) || visibleSibling(row, false);
    removeParticipantRow(row);
    updateParticipantRows();
    const addFirst = entries.closest("[data-participant-panel]").querySelector("[data-add-first-entry]");
    (adjacentRow?.querySelector('[name="name"]') || (addFirst.hidden ? participantSearch : addFirst)).focus();
  });

  function removeParticipantRow(row) {
    for (const input of row.querySelectorAll("input[list]")) {
      clearTimeout(entrySuggestionTimers.get(input));
      entrySuggestionTimers.delete(input);
      entrySuggestionRequests.get(input)?.abort();
      entrySuggestionRequests.delete(input);
    }
    row.remove();
  }

  function visibleSibling(row, down) {
    const direction = down ? "nextElementSibling" : "previousElementSibling";
    let target = row[direction];
    while (target?.hidden) target = target[direction];
    return target;
  }

  function clearParticipantDropTarget() {
    participantDropTarget?.classList.remove("assembly-drop-before", "assembly-drop-after");
    participantDropTarget = null;
  }

  function clearParticipantDrag() {
    clearParticipantDropTarget();
    draggedParticipantRow?.classList.remove("assembly-row-dragging");
    draggedParticipantRow = null;
  }

  function moveParticipantRow(row, target, after) {
    if (after) target.after(row);
    else target.before(row);
    row.querySelector('[data-row-action="move"]').focus();
    clearPdfPreview();
    find("review-status").textContent = `Linha movida para a posição ${row.sectionRowIndex + 1}.`;
  }

  for (const entries of [catalogEntries, zoomEntries]) {
    entries.addEventListener("dragstart", event => {
      const handle = event.target.closest('[data-row-action="move"]');
      if (!handle || exporting) return;
      draggedParticipantRow = handle.closest("tr");
      draggedParticipantRow.classList.add("assembly-row-dragging");
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", "participant-row");
    });
    entries.addEventListener("dragover", event => {
      const target = event.target.closest("tr");
      clearParticipantDropTarget();
      if (draggedParticipantRow?.parentElement !== entries || !target || target === draggedParticipantRow) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      const bounds = target.getBoundingClientRect();
      const after = event.clientY >= bounds.top + bounds.height / 2;
      target.classList.add(after ? "assembly-drop-after" : "assembly-drop-before");
      participantDropTarget = target;
    });
    entries.addEventListener("dragleave", event => {
      if (!entries.contains(event.relatedTarget)) clearParticipantDropTarget();
    });
    entries.addEventListener("drop", event => {
      if (draggedParticipantRow?.parentElement !== entries) return;
      const target = event.target.closest("tr");
      if (!target || target !== participantDropTarget) return;
      event.preventDefault();
      const after = target.classList.contains("assembly-drop-after");
      moveParticipantRow(draggedParticipantRow, target, after);
      clearParticipantDrag();
    });
    entries.addEventListener("dragend", clearParticipantDrag);
    entries.addEventListener("keydown", event => {
      const handle = event.target.closest('[data-row-action="move"]');
      if (!handle || !["ArrowUp", "ArrowDown"].includes(event.key)) return;
      event.preventDefault();
      const row = handle.closest("tr");
      const down = event.key === "ArrowDown";
      const target = visibleSibling(row, down);
      if (target) moveParticipantRow(row, target, down);
    });
  }

  review.addEventListener("invalid", event => {
    const panel = event.target.closest("[data-participant-panel]");
    if (panel && review.querySelector("input:invalid") === event.target) {
      if (event.target.closest("tr").hidden) participantSearch.value = "";
      selectParticipantTab(panel.dataset.participantPanel);
    }
  }, true);

  function collectParticipantRows() {
    const readRows = entries => Array.from(entries.rows, row => ({
      name: row.querySelector('[name="name"]').value,
      unit: row.querySelector('[name="unit"]').value,
    }));
    const pairKey = ({name, unit}) => name.trim() && unit.trim()
      ? JSON.stringify([normalizeParticipantText(name), normalizeParticipantText(unit)]) : "";
    const catalog = readRows(catalogEntries);
    const matches = new Map();
    for (const entry of catalog) {
      const key = pairKey(entry);
      if (key) matches.set(key, (matches.get(key) || 0) + 1);
    }
    const zoomOnly = readRows(zoomEntries).filter(entry => {
      const key = pairKey(entry);
      const count = matches.get(key);
      if (!count) return true;
      matches.set(key, count - 1);
      return false;
    });
    return [...catalog, ...zoomOnly];
  }

  function clearEntrySuggestions() {
    for (const timer of entrySuggestionTimers.values()) clearTimeout(timer);
    for (const controller of entrySuggestionRequests.values()) controller.abort();
    entrySuggestionTimers.clear();
    entrySuggestionRequests.clear();
  }

  function searchEntrySuggestions(input, field) {
    clearTimeout(entrySuggestionTimers.get(input));
    entrySuggestionRequests.get(input)?.abort();
    const options = input.list;
    options?.replaceChildren();
    const query = input.value.trim();
    const requestedJobId = jobId;
    if (!options || query.length < 2 || !requestedJobId || exporting) return;

    const controller = new AbortController();
    entrySuggestionRequests.set(input, controller);
    const timer = setTimeout(async () => {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]);
      const url = new URL(root.dataset.preview + "/" + encodeURIComponent(requestedJobId) + "/suggestions", location.href);
      url.searchParams.set("field", field);
      url.searchParams.set("q", query);
      try {
        const {suggestions} = await (await request(url, {signal})).json();
        if (signal.aborted || !input.isConnected || jobId !== requestedJobId || input.value.trim() !== query) return;
        options.replaceChildren(...suggestions.map(value => {
          const option = document.createElement("option");
          option.value = value;
          return option;
        }));
      } catch {
        // SugestÃµes sÃ£o auxiliares; a ediÃ§Ã£o manual continua disponÃ­vel quando o cadastro falha.
      } finally {
        if (entrySuggestionRequests.get(input) === controller) entrySuggestionRequests.delete(input);
      }
    }, 220);
    entrySuggestionTimers.set(input, timer);
  }

  function focusNextParticipantField(input) {
    const fields = Array.from(input.closest("[data-entries]").querySelectorAll("tr:not([hidden]) input[list]"));
    const currentIndex = fields.indexOf(input);
    if (currentIndex < 0) return;
    fields[currentIndex + 1]?.focus();
  }

  function fillHeader(header) {
    for (const key of ["name", "cep", "address"]) {
      review.elements["header_" + key].value = header[key];
    }
  }

  function setLinkedCompany(result) {
    linkedCompany = result.company_ref || (result.company_code ? {source: "systemar", id: result.company_code} : null);
    const label = participantTabs[0].querySelector("[data-tab-label]");
    const sourceName = catalogNames[linkedCompany?.source];
    label.textContent = sourceName ? `Cadastro do condomínio (${sourceName})` : "Cadastro do condomínio";
  }

  function renderReview(result) {
    participantSearch.value = "";
    setLinkedCompany(result);
    renderEntries(result);
    manualRequired = false;
    fillHeader(result.header);
    find("company").textContent = selection.meeting.topic;
    review.elements.remember_header.checked = false;
    const addressMessage = {
      saved: "Endereço salvo em relatório anterior.",
      systemar: result.header.address ? "Endereço do Systemar." : "Endereço ausente no Systemar. Preencha os dados do condomínio.",
      catalog: "Endereço do cadastro local.",
      almah: "Endereço da listagem Almah. Confira os dados reconhecidos no documento.",
    }[result.address_origin];
    const catalogMessage = {
      unavailable: "Systemar indisponível. Confira os dados do condomínio e dos participantes.",
      unmatched: "Condomínio sem correspondência única no Systemar. Confira os dados antes de gerar o PDF.",
      owners_unavailable: "Cadastro de unidades indisponível. Confira a lista de presença.",
    }[result.catalog_status];
    find("address-status").textContent = [addressMessage, catalogMessage].filter(Boolean).join(" ");
    dialog.close();
    list.hidden = true;
    review.hidden = false;
    find("back").focus();
  }

  async function loadReview(id, signal) {
    let response;
    do {
      response = await request(root.dataset.preview + "/" + encodeURIComponent(id), {signal});
      if (response.status === 202) await wait(signal);
    } while (response.status === 202 && !signal.aborted);
    signal.throwIfAborted();
    return response.json();
  }

  function closeSuggestions() {
    clearTimeout(searchTimer);
    companySearch?.abort();
    companyOptions.replaceChildren();
    companyOptions.hidden = true;
    activeOption = -1;
    companyName.setAttribute("aria-expanded", "false");
    companyName.removeAttribute("aria-activedescendant");
  }

  async function searchCompanies(query) {
    const controller = new AbortController();
    companySearch = controller;
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]);
    const url = new URL(root.dataset.condominiums, location.href);
    url.searchParams.set("q", query);
    try {
      const {companies} = await (await request(url, {signal})).json();
      if (signal.aborted) return;
      for (const [index, company] of companies.entries()) {
        const item = document.createElement("li");
        item.id = "assembly-company-option-" + index;
        item.setAttribute("role", "option");
        item.setAttribute("aria-selected", "false");
        const locationLabel = [company.city, company.state].filter(Boolean).join("/");
        const sourceName = catalogNames[company.source] || "Systemar";
        item.textContent = [company.code, company.name, locationLabel, sourceName].filter(Boolean).join(" – ");
        item.addEventListener("mousedown", event => event.preventDefault());
        item.addEventListener("click", () => changeCompany({
          source: company.source || "systemar", id: company.id || company.code,
        }));
        companyOptions.append(item);
      }
      companyOptions.hidden = !companies.length;
      companyName.setAttribute("aria-expanded", String(Boolean(companies.length)));
      if (!companies.length) addressStatus.textContent = "Nenhum condomínio encontrado nos cadastros.";
    } catch (error) {
      if (!controller.signal.aborted) addressStatus.textContent = error.message;
    }
  }

  async function changeCompany(company) {
    if (!baseJobId || exporting) return;
    addressLookup?.abort();
    if (company) closeSuggestions();
    companyChange?.abort();
    const controller = new AbortController();
    companyChange = controller;
    applyingSelection = Boolean(company);
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(60000)]);
    const url = root.dataset.preview + "/" + encodeURIComponent(baseJobId) + "/condominium";
    addressStatus.textContent = "Atualizando o cadastro do relatório…";
    try {
      const payload = company?.source === "almah" ? company : {company_code: company?.id || ""};
      const {job_id: id} = await (await request(url, {payload, signal})).json();
      const result = await loadReview(id, signal);
      if (signal.aborted) return;
      jobId = id;
      setLinkedCompany(result);
      manualRequired = false;
      if (company) {
        fillHeader(result.company_header);
        closeSuggestions();
      }
      renderEntries(result);
      const sourceName = catalogNames[linkedCompany?.source];
      addressStatus.textContent = result.catalog_status === "owners_unavailable"
        ? "Unidades indisponíveis. Confira a lista de presença."
        : sourceName ? `Cadastro ${sourceName} aplicado. Confira o endereço e a lista de presença.` : "";
    } catch (error) {
      if (!controller.signal.aborted) addressStatus.textContent = error.message;
    } finally {
      if (companyChange === controller) companyChange = null;
    }
  }

  companyName.addEventListener("input", () => {
    closeSuggestions();
    if (companyChange && applyingSelection) {
      companyChange.abort();
      companyChange = null;
    }
    if (linkedCompany) {
      if (!manualRequired) {
        review.elements.header_address.value = "";
        review.elements.header_cep.value = "";
      }
      manualRequired = true;
      if (!companyChange) changeCompany(null);
    }
    const query = companyName.value.trim();
    if (query.length >= 2) searchTimer = setTimeout(() => searchCompanies(query), 250);
  });
  companyName.addEventListener("blur", closeSuggestions);
  companyName.addEventListener("keydown", event => {
    if (event.isComposing) return;
    if (event.key === "Escape") {
      closeSuggestions();
      return;
    }
    const options = companyOptions.children;
    if (event.key === "Enter") {
      event.preventDefault();
      if (activeOption >= 0) options[activeOption].click();
      return;
    }
    if (!options.length) return;
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    if (activeOption >= 0) options[activeOption].setAttribute("aria-selected", "false");
    const step = event.key === "ArrowDown" ? 1 : -1;
    activeOption = activeOption < 0 ? (step > 0 ? 0 : options.length - 1)
      : (activeOption + step + options.length) % options.length;
    const option = options[activeOption];
    option.setAttribute("aria-selected", "true");
    companyName.setAttribute("aria-activedescendant", option.id);
    option.scrollIntoView({block: "nearest"});
  });

  find("lookup-address").addEventListener("click", async () => {
    if (companyChange) {
      addressStatus.textContent = "Aguarde a atualização do condomínio.";
      return;
    }
    if (!linkedCompany || manualRequired) {
      addressStatus.textContent = "Selecione um condomínio nas sugestões do cadastro.";
      companyName.focus();
      return;
    }
    addressLookup?.abort();
    const controller = new AbortController();
    addressLookup = controller;
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]);
    const url = new URL(root.dataset.condominiums, location.href);
    const sourceName = catalogNames[linkedCompany.source];
    if (linkedCompany.source === "almah") {
      url.searchParams.set("source", linkedCompany.source);
      url.searchParams.set("id", linkedCompany.id);
    } else {
      url.searchParams.set("code", linkedCompany.id);
    }
    addressStatus.textContent = `Buscando endereço no cadastro ${sourceName}…`;
    try {
      const {address, cep} = await (await request(url, {signal})).json();
      signal.throwIfAborted();
      if (address) review.elements.header_address.value = address;
      if (cep) review.elements.header_cep.value = cep;
      if (address || cep) clearPdfPreview();
      addressStatus.textContent = address ? `Endereço consultado no cadastro ${sourceName}.` :
        "Endereço ausente no cadastro. Confira os dados manualmente.";
    } catch (error) {
      if (!controller.signal.aborted) addressStatus.textContent = error.message;
    } finally {
      if (addressLookup === controller) addressLookup = null;
    }
  });

  async function extract() {
    if (extracting || !selection) return;
    extracting = true;
    extractionForm.hidden = true;
    find("spinner").hidden = false;
    find("extraction-status").textContent = "Extraindo e processando a lista de presença…";
    const {account_alias, uuid} = selection.meeting;
    const signal = AbortSignal.timeout(240000);
    try {
      const payload = {account_alias, uuid};
      const started = await (await request(root.dataset.preview, {payload, signal})).json();
      jobId = baseJobId = started.job_id;
      renderReview(await loadReview(jobId, signal));
    } catch (error) {
      find("extraction-status").textContent = signal.aborted
        ? "A extração está demorando. Tente novamente em instantes." : error.message;
      extractionForm.hidden = false;
      find("close").focus();
    } finally {
      find("spinner").hidden = true;
      extracting = false;
    }
  }

  dialog.addEventListener("cancel", event => { if (extracting) event.preventDefault(); });
  find("close").addEventListener("click", () => dialog.close());
  extractionForm.addEventListener("submit", event => {
    event.preventDefault();
    extract();
  });
  find("back").addEventListener("click", () => {
    clearPdfPreview();
    closeSuggestions();
    addressLookup?.abort();
    companyChange?.abort();
    companyChange = null;
    jobId = baseJobId = null;
    review.hidden = true;
    list.hidden = false;
    selection.row.focus();
    if (!selection.row.isConnected) search.elements.topic.focus();
  });
  review.addEventListener("input", event => {
    if (event.target === participantSearch || event.target.matches("[data-select-participant], [data-select-visible]")) return;
    if (["header_name", "header_address", "header_cep"].includes(event.target.name)) addressLookup?.abort();
    if (["header_address", "header_cep"].includes(event.target.name) && !companyChange && !manualRequired) {
      find("address-status").textContent = "";
    }
    clearPdfPreview();
  });
  review.addEventListener("keydown", event => {
    const input = event.target;
    if (event.key === "Enter" && !event.isComposing &&
      (input === participantSearch || input.matches("[data-select-participant], [data-select-visible]") ||
        ["header_cep", "header_address"].includes(input.name))) {
      event.preventDefault();
      return;
    }
    if (event.key !== "Enter" || event.repeat || event.isComposing
      || !(input instanceof HTMLInputElement) || !input.closest("[data-entries]")) return;
    // Mantém o Enter nativo para aceitar uma sugestão; o envio implícito é barrado no submit.
    participantEnterTarget = input;
  });
  document.addEventListener("keyup", event => {
    if (event.key !== "Enter" || !participantEnterTarget) return;
    const input = participantEnterTarget;
    participantEnterTarget = null;
    if (input.isConnected) focusNextParticipantField(input);
  }, true);
  window.addEventListener("blur", () => { participantEnterTarget = null; });
  review.addEventListener("submit", async event => {
    event.preventDefault();
    if (participantEnterTarget) return;
    if (!jobId || !event.submitter || exporting) return;
    addressLookup?.abort();
    if (companyChange || manualRequired) {
      addressStatus.textContent = companyChange ? "Aguarde a atualização do condomínio." : "Edite o nome ou selecione um condomínio para atualizar a lista.";
      return;
    }
    closeSuggestions();
    const format = event.submitter.value;
    const payload = {job_id: jobId};
    if (format !== "csv") {
      payload.header = Object.fromEntries(["name", "address", "cep"].map(key => [key, review.elements["header_" + key].value]));
      payload.remember_header = review.elements.remember_header.checked;
    }
    if (format !== "csv") payload.entries = collectParticipantRows();
    const status = find("review-status");
    exporting = true;
    const controls = [...review.querySelectorAll("button:not(:disabled), input:not(:disabled), select:not(:disabled)")];
    controls.forEach(control => { control.disabled = true; });
    status.textContent = "Preparando arquivo…";
    try {
      const response = await request(root.dataset[format], {payload, signal: AbortSignal.timeout(60000)});
      const url = URL.createObjectURL(await response.blob());
      if (format === "previewPdf") {
        clearPdfPreview();
        previewUrl = url;
        frame.src = url;
        frame.hidden = false;
        find("preview-message").hidden = true;
        status.textContent = "Prévia atualizada.";
      } else {
        const link = document.createElement("a");
        link.href = url;
        const prefix = format === "pdf" ? "lista-de-presenca" : "participantes";
        link.download = `${prefix}-${selection.meeting.meeting_id}.${format}`;
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        status.textContent = "Arquivo gerado. Confira os downloads do navegador.";
      }
    } catch (error) {
      status.textContent = error.message;
    } finally {
      controls.forEach(control => { control.disabled = false; });
      exporting = false;
    }
  });

  loadMeetings();
})();
