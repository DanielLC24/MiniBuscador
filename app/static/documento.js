const documentId = decodeURIComponent(window.location.pathname.split("/").filter(Boolean).at(-1) || "");
const articleTitle = document.querySelector("#article-title");

function areaVisible(area) {
  const limpia = String(area || "")
    .replace(/art[ií]culo informativo de prueba/gi, "Información académica")
    .replace(/\b(prueba|temporal|artificial)\b/gi, "")
    .replace(/\s+/g, " ").trim();
  return limpia || "Información académica";
}

function procedenciaVisible(procedencia) {
  const url = String(procedencia || "").match(/https?:\/\/[^\s]+/)?.[0]?.replace(/[.,;]+$/, "");
  return url ? `Fuente: Wikipedia en español · ${url}` : String(procedencia || "");
}

document.querySelector("#back-button").addEventListener("click", () => {
  if (window.history.length > 1) window.history.back();
  else window.location.assign("/");
});
document.querySelector("#forward-button").addEventListener("click", () => window.history.forward());
document.querySelector("#reload-button").addEventListener("click", () => window.location.reload());

function addRelatedLinks(documents, total, emptyMessage) {
  const list = document.querySelector("#related-links");
  const listaSegura = Array.isArray(documents) ? documents : [];
  const totalSeguro = Number.isFinite(Number(total)) ? Number(total) : listaSegura.length;
  if (!listaSegura.length) {
    const empty = document.createElement("p");
    empty.className = "related-empty";
    empty.textContent = emptyMessage;
    list.append(empty);
    return;
  }
  for (const item of listaSegura) {
    const link = document.createElement("a");
    link.className = "related-link";
    link.href = `/documentos/${encodeURIComponent(item.id)}`;
    const title = document.createElement("strong");
    title.textContent = item.titulo;
    const faculty = document.createElement("span");
    faculty.textContent = item.facultad;
    link.append(title, faculty);
    list.append(link);
  }
  if (listaSegura.length < totalSeguro) {
    const note = document.createElement("p");
    note.className = "related-empty";
    note.textContent = `Mostrando ${listaSegura.length} de ${totalSeguro} conexiones.`;
    list.append(note);
  }
}

async function loadArticle() {
  try {
    const response = await fetch(`/api/documentos/${encodeURIComponent(documentId)}`);
    if (!response.ok) throw new Error("No se encontró este documento en el corpus.");
    const article = await response.json();
    articleTitle.textContent = article.titulo;
    document.title = `${article.titulo} | Buscador BUAP`;
    document.querySelector("#article-faculty").textContent = article.facultad;
    document.querySelector("#article-area").textContent = areaVisible(article.area_o_subtema);
    document.querySelector("#article-source").textContent = procedenciaVisible(article.procedencia);

    const keywordBox = document.querySelector("#article-keywords");
    for (const keyword of article.palabras_clave || []) {
      const chip = document.createElement("span");
      chip.className = "keyword-chip";
      chip.textContent = keyword;
      keywordBox.append(chip);
    }

    const body = document.querySelector("#article-body");
    const paragraphs = String(article.texto || "").split(/\n\s*\n/).filter(Boolean);
    for (const paragraph of paragraphs.length ? paragraphs : [String(article.texto || "")]) {
      const element = document.createElement("p");
      element.textContent = paragraph.trim();
      body.append(element);
    }

    let related = {};
    try {
      const relatedResponse = await fetch(`/api/documentos/${encodeURIComponent(documentId)}/relacionados`);
      if (relatedResponse.ok) related = await relatedResponse.json();
    } catch {
      // La lectura del artículo no depende de la consulta de conexiones.
    }
    const vecinosAnteriores = [
      ...(Array.isArray(related.enlaces_salientes) ? related.enlaces_salientes : []),
      ...(Array.isArray(related.enlaces_entrantes) ? related.enlaces_entrantes : []),
      ...(Array.isArray(related.enlaces_explicitos) ? related.enlaces_explicitos : []),
    ];
    const listaRelacionados = Array.isArray(related.enlaces_relacionados)
      ? related.enlaces_relacionados
      : [...new Map(vecinosAnteriores.filter((item) => item?.id).map((item) => [item.id, item])).values()];
    const totalRelacionados = Number.isFinite(Number(related.total)) ? Number(related.total) : listaRelacionados.length;
    addRelatedLinks(listaRelacionados, totalRelacionados, "Este documento no tiene enlaces relacionados.");
    document.querySelector("#back-to-results").href = document.referrer.startsWith(window.location.origin) ? document.referrer : "/";
  } catch (error) {
    document.querySelector("#article-faculty").textContent = "No disponible";
    articleTitle.textContent = error.message;
    document.querySelector("#article-body").textContent = "Regresa al buscador y abre un documento que esté cargado en el corpus.";
  }
}

loadArticle();
