"""Genera un corpus de consulta con artículos informativos de Wikipedia.

Selecciona artículos por áreas académicas, excluye biografías cuando puede
identificarlas y recorta cada texto a 1,000 palabras para organizar la consulta
por facultad y sus relaciones documentales.
"""

from __future__ import annotations

import html
import json
import re
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from app.main import generar_enlaces_tematicos

OUTPUT_DIR = ROOT / "data" / "prueba_wikipedia_estudiantil"
API_URL = "https://es.wikipedia.org/w/api.php"
USER_AGENT = "MiniBuscadorBUAP-Test/0.2 (proyecto académico; https://www.buap.mx/)"
WORDS_PER_DOCUMENT = 1000
RESULTS_PER_QUERY = 30
CONTENT_BATCH_SIZE = 10
REQUEST_PAUSE = 0.36

FACULTADES = [
    ("administracion", "Facultad de Administración", ["administración de empresas organización empresarial", "gestión empresarial estrategia operaciones"]),
    ("arquitectura", "Facultad de Arquitectura", ["arquitectura urbanismo edificios", "diseño arquitectónico construcción sostenible"]),
    ("artes", "Facultad de Artes", ["música teatro danza artes escénicas", "composición musical historia del teatro"]),
    ("artes_plasticas_audiovisuales", "Facultad de Artes Plásticas y Audiovisuales", ["artes visuales pintura escultura", "fotografía cine arte contemporáneo"]),
    ("ciencias_agricolas_pecuarias", "Facultad de Ciencias Agrícolas y Pecuarias", ["agricultura cultivos agronomía", "ganadería suelos producción agropecuaria"]),
    ("ciencias_biologicas", "Facultad de Ciencias Biológicas", ["biología ecología biodiversidad", "genética evolución microbiología"]),
    ("ciencias_computacion", "Facultad de Ciencias de la Computación", ["informática programación algoritmos", "software inteligencia artificial bases de datos"]),
    ("ciencias_comunicacion", "Facultad de Ciencias de la Comunicación", ["comunicación social periodismo medios", "comunicación digital teoría de la comunicación"]),
    ("ciencias_electronica", "Facultad de Ciencias de la Electrónica", ["electrónica circuitos sensores", "telecomunicaciones sistemas digitales"]),
    ("ciencias_fisico_matematicas", "Facultad de Ciencias Físico Matemáticas", ["matemáticas álgebra cálculo estadística", "física mecánica termodinámica electromagnetismo"]),
    ("ciencias_politicas_sociales", "Facultad de Ciencias Políticas y Sociales", ["sociología sociedad cultura", "ciencia política políticas públicas"]),
    ("ciencias_quimicas", "Facultad de Ciencias Químicas", ["química orgánica inorgánica laboratorio", "química analítica materiales reacciones químicas"]),
    ("contaduria_publica", "Facultad de Contaduría Pública", ["contabilidad financiera auditoría", "contabilidad costos estados financieros"]),
    ("cultura_fisica", "Facultad de Cultura Física", ["deporte actividad física entrenamiento", "fisiología del ejercicio educación física"]),
    ("derecho", "Facultad de Derecho", ["derecho legislación sistema jurídico", "derechos humanos derecho constitucional"]),
    ("economia", "Facultad de Economía", ["economía microeconomía macroeconomía", "mercados desarrollo económico comercio"]),
    ("enfermeria", "Facultad de Enfermería", ["enfermería cuidado de la salud", "salud pública atención primaria cuidados"]),
    ("estomatologia", "Facultad de Estomatología", ["odontología salud bucal dientes", "higiene oral anatomía dental"]),
    ("filosofia_letras", "Facultad de Filosofía y Letras", ["filosofía ética conocimiento", "literatura lingüística historia de las ideas"]),
    ("ingenieria", "Facultad de Ingeniería", ["ingeniería civil mecánica industrial", "ingeniería materiales energía estructuras"]),
    ("ingenieria_quimica", "Facultad de Ingeniería Química", ["ingeniería química procesos industriales", "operaciones unitarias reactores químicos"]),
    ("lenguas", "Facultad de Lenguas", ["lingüística idiomas traducción", "enseñanza de lenguas gramática comunicación intercultural"]),
    ("medicina", "Facultad de Medicina", ["medicina anatomía fisiología humana", "salud epidemiología enfermedades prevención"]),
    ("medicina_veterinaria_zootecnia", "Facultad de Medicina Veterinaria y Zootecnia", ["medicina veterinaria salud animal", "zootecnia bienestar animal producción pecuaria"]),
    ("psicologia", "Facultad de Psicología", ["psicología conducta cognición", "psicología social aprendizaje salud mental"]),
]

BIO_TERMS = (
    "biograf", "nacidos", "fallecidos", "personas", "escritores", "políticos", "politicos",
    "científicos", "cientificos", "filósofos", "filosofos", "actores", "actrices", "cantantes",
    "deportistas", "futbolistas", "jugadores", "presidentes", "reyes", "militares", "autores",
    "poetas", "profesores", "compositores", "pintores", "alcaldes", "desambiguación",
)
TITLE_PARTICLES = {"de", "del", "la", "las", "los", "el", "y", "en", "por", "para"}


def api_get(params: dict[str, str]) -> dict:
    request = Request(
        f"{API_URL}?{urlencode(params)}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    for intento in range(5):
        try:
            with urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code not in (429, 503) or intento == 4:
                raise
            time.sleep(max(int(error.headers.get("Retry-After", 2 ** intento)), 1))
        except URLError:
            if intento == 4:
                raise
            time.sleep(2 ** intento)
    raise RuntimeError("La API no devolvió respuesta.")


def buscar_candidatos() -> tuple[dict[str, list[int]], dict[int, dict]]:
    por_facultad: dict[str, list[int]] = {}
    paginas: dict[int, dict] = {}
    for facultad_id, _, consultas in FACULTADES:
        ids_facultad: list[int] = []
        for consulta in consultas:
            data = api_get({
                "action": "query", "format": "json", "formatversion": "2",
                "list": "search", "srsearch": consulta, "srnamespace": "0",
                "srlimit": str(RESULTS_PER_QUERY),
            })
            for resultado in data.get("query", {}).get("search", []):
                pagina_id = resultado.get("pageid")
                if pagina_id and pagina_id not in paginas:
                    paginas[pagina_id] = {"id": pagina_id, "title": resultado["title"]}
                if pagina_id and pagina_id not in ids_facultad:
                    ids_facultad.append(pagina_id)
            time.sleep(REQUEST_PAUSE)
        por_facultad[facultad_id] = ids_facultad
        print(f"Candidatos para {facultad_id}: {len(ids_facultad)}", flush=True)
    return por_facultad, paginas


def obtener_wikitexto(paginas: dict[int, dict]) -> dict[int, dict]:
    ids = list(paginas)
    contenido: dict[int, dict] = {}
    for inicio in range(0, len(ids), CONTENT_BATCH_SIZE):
        lote_ids = ids[inicio : inicio + CONTENT_BATCH_SIZE]
        data = api_get({
            "action": "query", "format": "json", "formatversion": "2",
            "prop": "revisions|categories", "pageids": "|".join(map(str, lote_ids)),
            "rvprop": "content", "rvslots": "main", "cllimit": "50",
        })
        for pagina in data.get("query", {}).get("pages", []):
            revisiones = pagina.get("revisions", [])
            wikitexto = ""
            if revisiones:
                slots = revisiones[0].get("slots", {})
                wikitexto = slots.get("main", {}).get("content", "")
            contenido[pagina["pageid"]] = {
                "title": pagina.get("title", paginas[pagina["pageid"]]["title"]),
                "wikitext": wikitexto,
                "categories": [c.get("title", "") for c in pagina.get("categories", [])],
            }
        if (inicio // CONTENT_BATCH_SIZE + 1) % 10 == 0 or inicio + CONTENT_BATCH_SIZE >= len(ids):
            print(f"Texto completo recuperado para {min(inicio + CONTENT_BATCH_SIZE, len(ids))}/{len(ids)} páginas", flush=True)
        time.sleep(REQUEST_PAUSE)
    return contenido


def limpiar_wikitexto(texto: str) -> str:
    texto = re.sub(r"<!--.*?-->", " ", texto, flags=re.DOTALL)
    texto = re.sub(r"(?is)<(ref|gallery|math|nowiki|timeline|score)[^>]*>.*?</\1\s*>", " ", texto)
    texto = re.sub(r"(?is)<ref\b[^>]*/\s*>", " ", texto)
    texto = re.sub(r"(?is)\{\|.*?\|\}", " ", texto, flags=re.DOTALL)
    for _ in range(40):
        limpio = re.sub(r"\{\{[^{}]*\}\}", " ", texto)
        if limpio == texto:
            break
        texto = limpio
    texto = re.sub(r"(?im)^\s*\[\[(?:categoría|category|archivo|file):[^\]]*\]\]\s*$", " ", texto)
    texto = re.sub(r"\[\[(?:categoría|category|archivo|file):[^\]]*\]\]", " ", texto, flags=re.IGNORECASE)
    texto = re.sub(r"\[\[[^\]|]+\|([^\]]+)\]\]", r"\1", texto)
    texto = re.sub(r"\[\[([^\]]+)\]\]", r"\1", texto)
    texto = re.sub(r"\[(?:https?://\S+\s+)?([^\]]+)\]", r"\1", texto)
    texto = re.sub(r"(?is)<br\s*/?>|</p\s*>|</div\s*>|</li\s*>|</h\d\s*>", " ", texto)
    texto = re.sub(r"(?is)<[^>]+>", " ", texto)
    texto = texto.replace("'''", " ").replace("''", " ")
    texto = re.sub(r"(?m)^\s*[=*#;:|!{}]+\s*", " ", texto)
    texto = re.sub(r"\s+", " ", html.unescape(texto)).strip()
    return texto


def parece_biografia(titulo: str, categorias: list[str]) -> bool:
    categorias_normalizadas = " ".join(c.casefold() for c in categorias)
    if any(termino in categorias_normalizadas for termino in BIO_TERMS):
        return True
    palabras = titulo.split()
    if 2 <= len(palabras) <= 4:
        relevantes = [p for p in palabras if p.casefold() not in TITLE_PARTICLES]
        if len(relevantes) >= 2 and all(p[:1].isupper() for p in relevantes):
            return True
    return False


def dividir_en_palabras(texto: str) -> list[str]:
    return texto.split()


def elegir_documentos(por_facultad: dict[str, list[int]], paginas: dict[int, dict], contenido: dict[int, dict]) -> list[dict]:
    articulo_limpio: dict[int, dict] = {}
    for pagina_id, datos in contenido.items():
        titulo = datos.get("title", paginas[pagina_id]["title"])
        if parece_biografia(titulo, datos.get("categories", [])):
            continue
        texto = limpiar_wikitexto(datos.get("wikitext", ""))
        palabras = dividir_en_palabras(texto)
        if len(palabras) >= WORDS_PER_DOCUMENT:
            articulo_limpio[pagina_id] = {"titulo": titulo, "palabras": palabras}

    seleccionados: list[dict] = []
    ids_usados: set[int] = set()
    faltantes: dict[str, int] = {}
    for facultad_id, facultad, _ in FACULTADES:
        elegidos = []
        for pagina_id in por_facultad[facultad_id]:
            if pagina_id in articulo_limpio and pagina_id not in ids_usados:
                articulo = articulo_limpio[pagina_id]
                elegidos.append({"facultad_id": facultad_id, "facultad": facultad, **articulo})
                ids_usados.add(pagina_id)
            if len(elegidos) == 20:
                break
        faltantes[facultad_id] = 20 - len(elegidos)
        seleccionados.extend(elegidos)

    disponibles = [
        {"titulo": datos["titulo"], "palabras": datos["palabras"]}
        for pagina_id, datos in articulo_limpio.items() if pagina_id not in ids_usados
    ]
    indice = 0
    for facultad_id, facultad, _ in FACULTADES:
        while faltantes[facultad_id] > 0 and indice < len(disponibles):
            articulo = disponibles[indice]
            indice += 1
            seleccionados.append({"facultad_id": facultad_id, "facultad": facultad, **articulo})
            faltantes[facultad_id] -= 1

    if len(seleccionados) != 500:
        resumen = ", ".join(f"{k}: faltan {v}" for k, v in faltantes.items() if v)
        raise RuntimeError(f"No se encontraron 500 artículos informativos de 1,000 palabras. {resumen}")
    return seleccionados


def escribir_corpus(seleccionados: list[dict]) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ids = [f"wiki_estudio_{i + 1:03d}" for i in range(len(seleccionados))]
    for i, articulo in enumerate(seleccionados):
        documento_id = ids[i]
        titulo = articulo["titulo"]
        url = "https://es.wikipedia.org/wiki/" + quote(titulo.replace(" ", "_"), safe="_()")
        texto = " ".join(articulo["palabras"][:WORDS_PER_DOCUMENT])
        palabras_clave = list(dict.fromkeys(re.findall(r"[\w-]+", titulo.casefold())))[:6]
        documento = {
            "id": documento_id,
            "titulo": titulo,
            "facultad_id": articulo["facultad_id"],
            "facultad": articulo["facultad"],
            "area_o_subtema": "Información académica",
            "palabras_clave": palabras_clave,
            "texto": texto,
            "enlaces": [],
            "procedencia": f"Fuente: Wikipedia en español · {url}",
        }
        (OUTPUT_DIR / f"{documento_id}.json").write_text(
            json.dumps(documento, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    documentos = [
        json.loads(ruta.read_text(encoding="utf-8"))
        for ruta in sorted(OUTPUT_DIR.glob("wiki_estudio_*.json"))
    ]
    enlaces_por_id = generar_enlaces_tematicos(documentos, cantidad=3)
    for documento in documentos:
        documento["enlaces"] = enlaces_por_id.get(documento["id"], [])
        ruta = OUTPUT_DIR / f"{documento['id']}.json"
        ruta.write_text(json.dumps(documento, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    (OUTPUT_DIR / "README.txt").write_text(
        "Corpus BUAP: 500 artículos informativos de Wikipedia en español.\n"
        "Cada texto contiene exactamente 1,000 palabras. Se filtraron páginas biográficas\n"
        "cuando fue posible mediante categorías y títulos. Los documentos están organizados\n"
        "por facultad y enlazados por similitud TF-IDF de título, palabras clave y contenido.\n"
        "Cada JSON incluye la URL del artículo fuente.\n",
        encoding="utf-8",
    )


def main() -> None:
    if len(FACULTADES) != 25:
        raise RuntimeError("Se requieren exactamente 25 facultades.")
    print("Buscando artículos informativos por áreas académicas…", flush=True)
    por_facultad, paginas = buscar_candidatos()
    print(f"Recuperando texto completo de {len(paginas)} páginas candidatas…", flush=True)
    contenido = obtener_wikitexto(paginas)
    seleccionados = elegir_documentos(por_facultad, paginas, contenido)
    escribir_corpus(seleccionados)
    print(f"Listo: 500 artículos informativos, 1,000 palabras cada uno, en {OUTPUT_DIR}", flush=True)


if __name__ == "__main__":
    main()
