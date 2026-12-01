const select = document.querySelector("#meeting");
const details = document.querySelector("#meeting-details");
const roster = document.querySelector("#roster");
const table = document.querySelector("#participants");
const body = table.tBodies[0];
const count = document.querySelector("#count");
const empty = document.querySelector("#empty-state");
const feedback = document.querySelector("#feedback");
const generate = document.querySelector("#generate");
const reset = document.querySelector("#reset");

const formatTime = new Intl.DateTimeFormat("pt-BR", {
  dateStyle: "short", timeStyle: "short", timeZone: "America/Sao_Paulo",
});
let meetings = new Map();
let original = [];
let activeMeeting = "";
let selectionVersion = 0;

async function request(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.error || "Não foi possível concluir a operação. Tente novamente.");
  }
  return response;
}

function showFeedback(message, error = false) {
  feedback.textContent = message;
  feedback.dataset.error = String(error);
}

function renderRows(entries, fallback) {
  table.hidden = count.hidden = reset.hidden = entries.length === 0;
  empty.hidden = entries.length > 0;
  generate.disabled = entries.length === 0;
  empty.textContent = fallback;
  count.textContent = entries.length === 1 ? "1 participante" : entries.length + " participantes";
  body.replaceChildren();

  entries.forEach(({name, unit}, index) => {
    const row = body.insertRow();
    for (const [field, label, value, maxLength] of [
      ["name", "Nome", name, 150],
      ["unit", "Unidade", unit, 24],
    ]) {
      const input = document.createElement("input");
      input.value = value;
      input.name = field;
      input.maxLength = maxLength;
      input.required = field === "name";
      input.setAttribute("aria-label", label + " do participante " + (index + 1));
      if (field === "unit") input.placeholder = "—";
      row.insertCell().append(input);
    }
  });
}

function readRows() {
  return Array.from(body.rows, row => ({
    name: row.querySelector('[name="name"]').value,
    unit: row.querySelector('[name="unit"]').value,
  }));
}

async function loadMeetingOptions() {
  try {
    const items = await (await request("/api/meetings")).json();
    meetings = new Map(items.map(item => [item.id, item]));
    select.replaceChildren(new Option(items.length ? "Escolha uma reunião" : "Nenhuma reunião disponível", ""));
    for (const item of items) {
      const description = [item.topic, formatTime.format(new Date(item.startTime)), item.host].join(" · ");
      select.add(new Option(description, item.id));
    }
    select.disabled = items.length === 0;
    if (!items.length) renderRows([], "Nenhuma reunião disponível.");
  } catch (error) {
    select.options[0].text = "Falha ao carregar reuniões";
    renderRows([], "Recarregue a página para tentar novamente.");
    showFeedback(error.message, true);
  }
}

select.addEventListener("change", async () => {
  if (JSON.stringify(readRows()) !== JSON.stringify(original)
      && !window.confirm("Descartar as alterações da reunião atual?")) {
    select.value = activeMeeting;
    return;
  }

  const version = ++selectionVersion;
  activeMeeting = select.value;
  const meeting = meetings.get(activeMeeting);
  showFeedback("");
  original = [];
  details.hidden = !meeting;
  renderRows([], meeting ? "Carregando participantes…" : "Selecione uma reunião para carregar a lista.");
  if (!meeting) return;

  document.querySelector("#company").textContent = meeting.company;
  document.querySelector("#host").textContent = meeting.host;
  document.querySelector("#start-time").textContent = formatTime.format(new Date(meeting.startTime));
  document.querySelector("#zoom-id").textContent = meeting.id;
  try {
    const entries = await (await request("/api/participants/" + encodeURIComponent(meeting.id))).json();
    if (version !== selectionVersion) return;
    original = entries;
    renderRows(original, "Esta reunião não tem participantes para exportar.");
  } catch (error) {
    if (version !== selectionVersion) return;
    renderRows([], "Selecione novamente a reunião para tentar carregar a lista.");
    select.value = activeMeeting = "";
    details.hidden = true;
    showFeedback(error.message, true);
  }
});

reset.addEventListener("click", () => {
  renderRows(original, "");
  showFeedback("Lista original restaurada.");
});

roster.addEventListener("submit", async event => {
  event.preventDefault();
  if (generate.disabled) return;
  const meetingId = activeMeeting;
  const entries = readRows();
  const controls = [select, generate, reset, ...body.querySelectorAll("input")];
  controls.forEach(control => control.disabled = true);
  showFeedback("Gerando o PDF…");
  try {
    const response = await request("/api/pdf", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({meetingId, entries}),
    });
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = "lista-de-presenca-" + meetingId + ".pdf";
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    showFeedback("PDF gerado. Confira os downloads do navegador.");
  } catch (error) {
    showFeedback(error.message, true);
  } finally {
    controls.forEach(control => control.disabled = false);
  }
});

loadMeetingOptions();
