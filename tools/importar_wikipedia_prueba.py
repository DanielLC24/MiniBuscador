"""Crea un corpus temporal de 500 documentos para probar el mini buscador BUAP.

Los artículos se seleccionan de Wikipedia en español. La facultad se asigna
artificialmente, 20 documentos por facultad; no representa una relación temática.
"""

from __future__ import annotations

import json
import random
import re
import time
import unicodedata
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "data" / "prueba_wikipedia"
API_URL = "https://es.wikipedia.org/w/api.php"
USER_AGENT = "MiniBuscadorBUAP-Test/0.1 (proyecto académico; https://www.buap.mx/)"
TOTAL = 500
PAGE_BATCH = 10
REQUEST_PAUSE = 0.5

FACULTADES = [
    ("administracion", "Facultad de Administración"),
    ("arquitectura", "Facultad de Arquitectura"),
    ("artes", "Facultad de Artes"),
    ("artes_plasticas_audiovisuales", "Facultad de Artes Plásticas y Audiovisuales"),
    ("ciencias_agricolas_pecuarias", "Facultad de Ciencias Agrícolas y Pecuarias"),
    ("ciencias_biologicas", "Facultad de Ciencias Biológicas"),
    ("ciencias_computacion", "Facultad de Ciencias de la Computación"),
    ("ciencias_comunicacion", "Facultad de Ciencias de la Comunicación"),
    ("ciencias_electronica", "Facultad de Ciencias de la Electrónica"),
    ("ciencias_fisico_matematicas", "Facultad de Ciencias Físico Matemáticas"),
    ("ciencias_politicas_sociales", "Facultad de Ciencias Políticas y Sociales"),
    ("ciencias_quimicas", "Facultad de Ciencias Químicas"),
    ("contaduria_publica", "Facultad de Contaduría Pública"),
    ("cultura_fisica", "Facultad de Cultura Física"),
    ("derecho", "Facultad de Derecho"),
    ("economia", "Facultad de Economía"),
    ("enfermeria", "Facultad de Enfermería"),
    ("estomatologia", "Facultad de Estomatología"),
    ("filosofia_letras", "Facultad de Filosofía y Letras"),
    ("ingenieria", "Facultad de Ingeniería"),
    ("ingenieria_quimica", "Facultad de Ingeniería Química"),
    ("lenguas", "Facultad de Lenguas"),
    ("medicina", "Facultad de Medicina"),
    ("medicina_veterinaria_zootecnia", "Facultad de Medicina Veterinaria y Zootecnia"),
    ("psicologia", "Facultad de Psicología"),
]


def api_get(params: dict[str, str]) -> dict:
    request = Request(
        f"{API_URL}?{urlencode(params)}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    for intento in range(5):
        try:
            with urlopen(request, timeout=45) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code not in (429, 503) or intento == 4:
                raise
            espera = int(error.headers.get("Retry-After", 2 ** intento))
            time.sleep(max(espera, 1))
        except URLError:
            if intento == 4:
                raise
            time.sleep(2 ** intento)
    raise RuntimeError("La API no devolvió respuesta.")


def obtener_articulos_aleatorios() -> list[dict]:
    articulos: list[dict] = []
    ids_vistos: set[int] = set()
    continuacion: str | None = None
    while len(articulos) < TOTAL:
        parametros = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "list": "random",
            "rnnamespace": "0",
            "rnfilterredir": "nonredirects",
            "rnlimit": str(min(TOTAL - len(articulos), 500)),
        }
        if continuacion:
            parametros["rncontinue"] = continuacion
            parametros["continue"] = "-||"
        data = api_get(parametros)
        for pagina in data.get("query", {}).get("random", []):
            pagina_id = pagina.get("id")
            if pagina_id and pagina_id not in ids_vistos:
                articulos.append(pagina)
                ids_vistos.add(pagina_id)
        continuacion = data.get("continue", {}).get("rncontinue")
        if not continuacion and len(articulos) < TOTAL:
            continue
        time.sleep(REQUEST_PAUSE)
    return articulos[:TOTAL]


def normalizar_titulo(titulo: str) -> str:
    titulo = unicodedata.normalize("NFD", titulo.replace("_", " ").casefold())
    return "".join(c for c in titulo if unicodedata.category(c) != "Mn").strip()


def obtener_contenido_y_enlaces(articulos: list[dict]) -> dict[int, dict]:
    resultado: dict[int, dict] = {}
    for inicio in range(0, len(articulos), PAGE_BATCH):
        lote = articulos[inicio : inicio + PAGE_BATCH]
        parametros = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "prop": "extracts|links",
            "pageids": "|".join(str(pagina["id"]) for pagina in lote),
            "exintro": "1",
            "explaintext": "1",
            "exchars": "1200",
            "exlimit": str(len(lote)),
            "plnamespace": "0",
            "pllimit": "20",
        }
        data = api_get(parametros)
        for pagina in data.get("query", {}).get("pages", []):
            resultado[pagina["pageid"]] = pagina
        print(f"Recuperados {min(inicio + PAGE_BATCH, len(articulos))}/{len(articulos)} artículos", flush=True)
        time.sleep(REQUEST_PAUSE)
    return resultado


def palabras_clave(titulo: str) -> list[str]:
    palabras = [p for p in re.findall(r"[\w-]+", titulo.casefold()) if len(p) > 2]
    return list(dict.fromkeys(palabras))[:6]


def crear_documentos(articulos: list[dict], contenido: dict[int, dict]) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    id_por_titulo = {
        normalizar_titulo(pagina["title"]): f"wiki_prueba_{i + 1:03d}"
        for i, pagina in enumerate(articulos)
    }
    paginas_por_id = {pagina["id"]: pagina for pagina in articulos}

    for i, pagina in enumerate(articulos):
        documento_id = f"wiki_prueba_{i + 1:03d}"
        datos = contenido.get(pagina["id"], {})
        titulo = datos.get("title", pagina["title"])
        texto = re.sub(r"\s+", " ", str(datos.get("extract", ""))).strip()
        if not texto:
            texto = f"Extracto no disponible para el artículo {titulo}."

        enlaces: list[str] = []
        for enlace in datos.get("links", []):
            destino = id_por_titulo.get(normalizar_titulo(enlace.get("title", "")))
            if destino and destino != documento_id and destino not in enlaces:
                enlaces.append(destino)
            if len(enlaces) == 4:
                break

        enlaces_prueba: list[str] = []
        generador = random.Random(20261203 + i)
        cantidad_objetivo = generador.randint(2, 4)
        candidatos = [f"wiki_prueba_{j + 1:03d}" for j in range(TOTAL) if j != i and f"wiki_prueba_{j + 1:03d}" not in enlaces]
        generador.shuffle(candidatos)
        while len(enlaces) < cantidad_objetivo and candidatos:
            nuevo_enlace = candidatos.pop()
            enlaces.append(nuevo_enlace)
            enlaces_prueba.append(nuevo_enlace)

        facultad_id, facultad = FACULTADES[i // 20]
        url = "https://es.wikipedia.org/wiki/" + quote(titulo.replace(" ", "_"), safe="_()")
        procedencia = (
            f"Documento temporal de prueba. Extracto de Wikipedia en español: {url}. "
            "Facultad asignada artificialmente para probar filtros; no implica relación temática."
        )
        documento = {
            "id": documento_id,
            "titulo": titulo,
            "facultad_id": facultad_id,
            "facultad": facultad,
            "area_o_subtema": "Distribución temporal de prueba",
            "palabras_clave": palabras_clave(titulo),
            "texto": texto,
            "enlaces": enlaces,
            "enlaces_prueba": enlaces_prueba,
            "procedencia": procedencia + (
                " Los enlaces listados en enlaces_prueba son conexiones aleatorias añadidas para probar PageRank y la vista del grafo; no representan relación temática."
                if enlaces_prueba else ""
            ),
        }
        destino = OUTPUT_DIR / f"{documento_id}.json"
        destino.write_text(json.dumps(documento, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    (OUTPUT_DIR / "README.txt").write_text(
        "Corpus temporal de prueba: 500 extractos de Wikipedia en español.\n"
        "Se asignaron 20 artículos a cada facultad sin relación temática, solo para probar filtros.\n"
        "Las aristas usan enlaces Wikipedia que apuntan a páginas del lote cuando existen;\n"
        "se añaden aristas aleatorias de prueba para ejercitar PageRank y el grafo. No usar para evaluar\n"
        "relevancia académica. Cada JSON guarda la URL de su artículo fuente. Revisar licencia\n"
        "y atribución antes de redistribuir estos extractos.\n",
        encoding="utf-8",
    )


def main() -> None:
    if len(FACULTADES) * 20 != TOTAL:
        raise RuntimeError("La configuración debe asignar exactamente 20 artículos por facultad.")
    print("Solicitando 500 artículos aleatorios de Wikipedia en español…", flush=True)
    articulos = obtener_articulos_aleatorios()
    print("Descargando extractos y enlaces…", flush=True)
    contenido = obtener_contenido_y_enlaces(articulos)
    crear_documentos(articulos, contenido)
    print(f"Listo: 500 documentos temporales guardados en {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
