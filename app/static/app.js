const form = document.querySelector("#search-form");
const results = document.querySelector("#results");
const resultCount = document.querySelector("#result-count");
const corpusStatus = document.querySelector("#corpus-status");
let ultimaBusqueda = null;
let metricasEnCarga = false;

function areaVisible(area) {
  const limpia = String(area || "")
    .replace(/art[ií]culo informativo de prueba/gi, "Información académica")
    .replace(/\b(prueba|temporal|artificial)\b/gi, "")
    .replace(/\s+/g, " ").trim();
  return limpia || "Información académica";
}

async function loadStatus() {
  try {
    const response = await fetch("/api/estado");
    const data = await response.json();
    corpusStatus.textContent = `${data.documentos_json} documentos cargados`;
  } catch {
    corpusStatus.textContent = "Servidor no disponible";
  }
}

async function loadFaculties() {
  try {
    const response = await fetch("/api/facultades");
    const faculties = await response.json();
    const selector = document.querySelector("#faculty-filter");
    for (const faculty of faculties) {
      const option = document.createElement("option");
      option.value = faculty.id;
      option.textContent = faculty.nombre;
      selector.append(option);
    }
  } catch {
    // El filtro permanece disponible si la API aún no responde.
  }
}

function renderResults(data) {
  results.replaceChildren();
  resultCount.textContent = String(data.resultados.length);
  document.querySelector("#results-heading").textContent = data.consulta
    ? `Resultados para “${data.consulta}”`
    : "Documentos del corpus";
  ultimaBusqueda = data;

  if (!data.resultados.length) {
    const state = document.createElement("div");
    state.className = "empty-state";
    const message = document.createElement("p");
    message.textContent = data.mensaje || "Escribe una consulta para buscar en los documentos disponibles.";
    state.append(message);
    results.append(state);
    return;
  }

  for (const item of data.resultados) {
    const card = document.createElement("article");
    card.className = "result-card";
    const heading = document.createElement("h3");
    heading.textContent = item.titulo;
    const faculty = document.createElement("p");
    faculty.className = "result-meta";
    faculty.textContent = `${item.facultad} · ${areaVisible(item.area_o_subtema)}`;
    const snippet = document.createElement("p");
    snippet.className = "result-snippet";
    snippet.textContent = item.fragmento;
    const score = document.createElement("span");
    score.className = "match-badge";
    score.textContent = `PageRank global ${Number(item.pagerank).toFixed(6)} · ${item.terminos_coincidentes} términos coincidentes`;
    const readLink = document.createElement("a");
    readLink.className = "read-button";
    readLink.href = `/documentos/${encodeURIComponent(item.id)}`;
    readLink.textContent = "Leer documento →";
    card.append(heading, faculty, snippet, score, readLink);
    results.append(card);
  }
}

function metricCard(label, value) {
  const card = document.createElement("div");
  card.className = "metric-card";
  const name = document.createElement("span");
  name.textContent = label;
  const amount = document.createElement("strong");
  amount.textContent = value;
  card.append(name, amount);
  return card;
}

function renderEvaluation(evaluation, indexTimeMs, totalCorpus = null) {
  const cards = document.querySelector("#evaluation-cards");
  cards.replaceChildren();
  const method = evaluation.metodos?.bm25_pagerank;
  const hasQuery = Boolean(evaluation.consulta);
  document.querySelector("#evaluation-note").textContent = evaluation.disponible && method
    ? evaluation.consulta
      ? `Consulta “${evaluation.consulta}” · universo: ${evaluation.documentos_candidatos} documentos${evaluation.documentos_candidatos !== evaluation.total_documentos ? ` tras el filtro, de ${evaluation.total_documentos} totales` : ""} · R = ${evaluation.documentos_relevantes} documentos relevantes identificados según ${evaluation.fuente_relevancia || "la facultad asociada al tema"}.`
      : `${evaluation.numero_consultas} consultas · evaluación con ${evaluation.metodo || method.nombre || "BM25 + PageRank"}.`
    : "No fue posible formar consultas con este corpus.";
  if (!hasQuery && evaluation.disponible) {
    document.querySelector("#evaluation-note").textContent += " Haz una búsqueda para ver sus conteos y cobertura de colección.";
  }
  document.querySelector("#recall-chart-title").textContent = evaluation.consulta
    ? `Precisión y Recall · “${evaluation.consulta}”`
    : "Precisión y Recall · conjunto de consultas";
  if (!method) {
    drawRecallCurve([], []);
    return;
  }
  cards.append(
    metricCard("Documentos totales", String(evaluation.total_documentos ?? totalCorpus ?? "—")),
    metricCard("Documentos recuperados", hasQuery ? String(evaluation.numero_resultados) : "—"),
    metricCard("Relevantes recuperados", hasQuery ? String(evaluation.relevantes_recuperados) : "—"),
    metricCard("Precisión", Number(method.precision_at_k).toFixed(3)),
    metricCard("Precisión@R", method.precision_at_r == null ? "N/D" : Number(method.precision_at_r).toFixed(3)),
    metricCard("Exhaustividad (Recall)", Number(method.recall_at_k).toFixed(3)),
    metricCard("F1-score", Number(method.f1_at_k).toFixed(3)),
    metricCard("Colección recuperada", hasQuery ? `${Number(evaluation.porcentaje_coleccion_recuperada).toFixed(2)}%` : "—"),
    metricCard("MAP", Number(method.map).toFixed(3)),
    metricCard("Tiempo de indexación", `${Number(indexTimeMs).toFixed(2)} ms`),
  );
  drawRecallCurve(method.curva_11_puntos || [], evaluation.eje_recall || []);
}

function drawRecallCurve(precisionValues, recallValues) {
  const svg = document.querySelector("#recall-chart");
  const ns = "http://www.w3.org/2000/svg";
  svg.replaceChildren();
  const left = 56, top = 18, width = 550, height = 205;
  for (let step = 0; step <= 5; step++) {
    const value = step / 5;
    const y = top + height * (1 - value);
    const grid = document.createElementNS(ns, "line");
    grid.setAttribute("x1", left); grid.setAttribute("x2", left + width);
    grid.setAttribute("y1", y); grid.setAttribute("y2", y);
    grid.setAttribute("stroke", "#dce7ed"); grid.setAttribute("stroke-dasharray", "3 4");
    svg.append(grid);
    const yTick = document.createElementNS(ns, "text");
    yTick.setAttribute("x", left - 10); yTick.setAttribute("y", y + 4);
    yTick.setAttribute("text-anchor", "end"); yTick.setAttribute("font-size", "10"); yTick.setAttribute("fill", "#60778a");
    yTick.textContent = value.toFixed(1); svg.append(yTick);
    if (step % 1 === 0) {
      const x = left + width * value;
      const xTick = document.createElementNS(ns, "text");
      xTick.setAttribute("x", x); xTick.setAttribute("y", top + height + 17);
      xTick.setAttribute("text-anchor", "middle"); xTick.setAttribute("font-size", "10"); xTick.setAttribute("fill", "#60778a");
      xTick.textContent = value.toFixed(1); svg.append(xTick);
    }
  }
  const xAxis = document.createElementNS(ns, "line");
  xAxis.setAttribute("x1", left); xAxis.setAttribute("x2", left + width);
  xAxis.setAttribute("y1", top + height); xAxis.setAttribute("y2", top + height); xAxis.setAttribute("stroke", "#60778a"); svg.append(xAxis);
  const yAxis = document.createElementNS(ns, "line");
  yAxis.setAttribute("x1", left); yAxis.setAttribute("x2", left);
  yAxis.setAttribute("y1", top); yAxis.setAttribute("y2", top + height); yAxis.setAttribute("stroke", "#60778a"); svg.append(yAxis);
  const xLabel = document.createElementNS(ns, "text");
  xLabel.setAttribute("x", left + width / 2); xLabel.setAttribute("y", 270);
  xLabel.setAttribute("text-anchor", "middle"); xLabel.setAttribute("font-size", "11"); xLabel.setAttribute("fill", "#60778a");
  xLabel.textContent = "Recall"; svg.append(xLabel);
  const yLabel = document.createElementNS(ns, "text");
  yLabel.setAttribute("transform", `translate(15 ${top + height / 2}) rotate(-90)`);
  yLabel.setAttribute("text-anchor", "middle"); yLabel.setAttribute("font-size", "11"); yLabel.setAttribute("fill", "#60778a");
  yLabel.textContent = "Precisión"; svg.append(yLabel);
  if (precisionValues.length) {
    const points = precisionValues.map((precision, i) => {
      const recall = recallValues[i] ?? i / 10;
      return `${left + width * recall},${top + height * (1 - precision)}`;
    }).join(" ");
    const curve = document.createElementNS(ns, "polyline");
    curve.setAttribute("points", points); curve.setAttribute("fill", "none");
    curve.setAttribute("stroke", "#704687"); curve.setAttribute("stroke-width", "3");
    svg.append(curve);
  }
}

async function loadMetrics() {
  if (metricasEnCarga) return;
  metricasEnCarga = true;
  const cards = document.querySelector("#evaluation-cards");
  cards.replaceChildren(metricCard("Estado", "Calculando…"));
  try {
    const query = document.querySelector("#query").value.trim();
    const facultadId = document.querySelector("#faculty-filter").value;
    if (!query) {
      const response = await fetch("/api/estado");
      if (!response.ok) throw new Error("No se pudo consultar el estado del corpus.");
      const data = await response.json();
      document.querySelector("#evaluation-note").textContent = "Realiza una búsqueda para calcular las métricas y la curva de esa consulta.";
      document.querySelector("#recall-chart-title").textContent = "Precisión y Recall";
      cards.replaceChildren(metricCard("Documentos totales", String(data.documentos_json)));
      drawRecallCurve([], []);
      return;
    }
    if (ultimaBusqueda?.consulta?.trim() !== query || (ultimaBusqueda?.facultad_id || "") !== facultadId) {
      await performSearch(query);
    }
    if (ultimaBusqueda?.evaluacion && (ultimaBusqueda.facultad_id || "") === facultadId) {
      renderEvaluation(ultimaBusqueda.evaluacion, ultimaBusqueda.tiempo_indexacion_ms, ultimaBusqueda.total_documentos);
      return;
    }
    const params = new URLSearchParams();
    params.set("q", query);
    if (facultadId) params.set("facultad_id", facultadId);
    const response = await fetch(`/api/metricas?${params}`);
    if (!response.ok) throw new Error("No se pudieron cargar las métricas.");
    const data = await response.json();
    renderEvaluation(data.evaluacion, data.tiempo_indexacion_ms, data.documentos);
  } catch (error) {
    document.querySelector("#evaluation-note").textContent = error.message;
    cards.replaceChildren();
  } finally {
    metricasEnCarga = false;
  }
}

async function performSearch(queryValue) {
  const query = queryValue.trim();
  if (!query) return;
  const facultyId = document.querySelector("#faculty-filter").value;
  results.replaceChildren();
  try {
    const params = new URLSearchParams({ q: query });
    if (facultyId) params.set("facultad_id", facultyId);
    const response = await fetch(`/api/buscar?${params}`);
    if (!response.ok) throw new Error("No se pudo completar la búsqueda.");
    const data = await response.json();
    data.facultad_id = facultyId;
    renderResults(data);
  } catch {
    renderResults({
      consulta: query,
      facultad_id: facultyId,
      resultados: [],
      mensaje: "No se pudo conectar con el servidor.",
    });
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  await performSearch(document.querySelector("#query").value);
});

document.querySelectorAll("[data-panel]").forEach((button) => {
  button.addEventListener("click", () => {
    const panel = document.getElementById(button.dataset.panel);
    panel.showModal();
    if (button.dataset.panel === "metrics-panel") loadMetrics();
  });
});

document.querySelectorAll(".close-button").forEach((button) => {
  button.addEventListener("click", () => button.closest("dialog").close());
});

document.querySelectorAll("dialog").forEach((dialog) => {
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
});

loadStatus();
loadFaculties();
const initialQuery = new URLSearchParams(window.location.search).get("q");
if (initialQuery) {
  document.querySelector("#query").value = initialQuery;
  performSearch(initialQuery);
}
