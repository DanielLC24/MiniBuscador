import json
import os
import re
import time
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


BASE_DIR = Path(__file__).resolve().parent.parent
DOCUMENTS_DIR = Path(os.environ.get("BUAP_DOCUMENTS_DIR", BASE_DIR / "data" / "documentos"))
STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Mini buscador BUAP", version="0.1.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

_MOTOR_CACHE: dict | None = None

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

STOPWORDS = {
    "a", "al", "algo", "como", "con", "cual", "cuando", "de", "del", "desde",
    "donde", "el", "ella", "ellas", "ellos", "en", "entre", "era", "es", "esa",
    "ese", "eso", "esta", "este", "esto", "fue", "ha", "hay", "la", "las", "le",
    "les", "lo", "los", "mas", "me", "mi", "muy", "no", "o", "para", "pero",
    "por", "que", "se", "sin", "su", "sus", "te", "tu", "un", "una", "uno", "y",
}


def normalizar(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFD", texto.casefold())
    return "".join(caracter for caracter in descompuesto if unicodedata.category(caracter) != "Mn")


def cargar_documentos() -> tuple[list[dict], list[str]]:
    DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
    documentos = []
    errores = []
    for ruta in sorted(DOCUMENTS_DIR.glob("*.json")):
        try:
            with ruta.open("r", encoding="utf-8") as archivo:
                documento = json.load(archivo)
            if not isinstance(documento, dict) or not all(
                campo in documento
                for campo in ("id", "titulo", "facultad_id", "facultad", "texto", "enlaces")
            ):
                raise ValueError("faltan campos requeridos")
            documentos.append(documento)
        except (OSError, json.JSONDecodeError, ValueError) as error:
            errores.append(f"{ruta.name}: {error}")
    return documentos, errores


def tokens_indexables(texto: str) -> list[str]:
    return [
        token for token in re.findall(r"[\w]+", normalizar(texto), flags=re.UNICODE)
        if token not in STOPWORDS and len(token) > 1
    ]


def calcular_pagerank(documentos: list[dict], d: float = 0.85, eps: float = 1e-10, max_iter: int = 1000) -> tuple[np.ndarray, int, float, int]:
    n = len(documentos)
    if not n:
        return np.array([], dtype=float), 0, 0.0, 0
    posiciones = {doc.get("id"): i for i, doc in enumerate(documentos)}
    matriz = np.zeros((n, n), dtype=float)
    for origen, doc in enumerate(documentos):
        for destino_id in set(doc.get("enlaces", [])):
            destino = posiciones.get(destino_id)
            if destino is not None and destino != origen:
                matriz[origen, destino] = 1.0
    salientes = matriz.sum(axis=1)
    colgantes = salientes == 0
    pr = np.full(n, 1.0 / n)
    diferencia = 0.0
    for iteracion in range(1, max_iter + 1):
        contribuciones = np.zeros(n, dtype=float)
        activos = ~colgantes
        if np.any(activos):
            contribuciones = matriz.T @ np.where(activos, pr / np.where(activos, salientes, 1), 0.0)
        masa_colgante = pr[colgantes].sum() / n
        nuevo = (1.0 - d) / n + d * (contribuciones + masa_colgante)
        diferencia = float(np.linalg.norm(nuevo - pr))
        pr = nuevo
        if diferencia < eps:
            return pr, iteracion, diferencia, int(colgantes.sum())
    return pr, max_iter, diferencia, int(colgantes.sum())


def construir_indice(documentos: list[dict]) -> tuple[dict, Counter, list[int], list[int], list[Counter], float]:
    inicio = time.perf_counter()
    postings: dict[str, list[tuple[int, int]]] = {}
    frecuencias_totales: Counter = Counter()
    longitudes = []
    palabras_por_doc = []
    frecuencias_documento = []
    for i, doc in enumerate(documentos):
        texto_indice = " ".join([
            str(doc.get("titulo", "")), str(doc.get("area_o_subtema", "")),
            " ".join(map(str, doc.get("palabras_clave", []))), str(doc.get("texto", "")),
        ])
        tokens = tokens_indexables(texto_indice)
        conteos = Counter(tokens)
        frecuencias_documento.append(conteos)
        longitudes.append(len(tokens))
        palabras_por_doc.append(len(re.findall(r"\b\w+\b", str(doc.get("texto", "")), flags=re.UNICODE)))
        for termino, frecuencia in conteos.items():
            postings.setdefault(termino, []).append((i, frecuencia))
            frecuencias_totales[termino] += frecuencia
    segundos = time.perf_counter() - inicio
    return postings, frecuencias_totales, palabras_por_doc, longitudes, frecuencias_documento, segundos


def generar_enlaces_tematicos(documentos: list[dict], cantidad: int = 3) -> dict[str, list[str]]:
    """Devuelve los vecinos con mayor similitud TF-IDF para cada documento."""
    n = len(documentos)
    if n < 2:
        return {str(doc.get("id", "")): [] for doc in documentos}
    frecuencias_por_doc = []
    postings: dict[str, list[tuple[int, int]]] = {}
    for i, doc in enumerate(documentos):
        titulo = str(doc.get("titulo", ""))
        area = str(doc.get("area_o_subtema", ""))
        palabras = " ".join(map(str, doc.get("palabras_clave", [])))
        texto = str(doc.get("texto", ""))
        tokens = tokens_indexables(" ".join([titulo] * 3 + [area] * 2 + [palabras] * 3 + [texto]))
        frecuencias = Counter(tokens)
        frecuencias_por_doc.append(frecuencias)
        for termino, tf in frecuencias.items():
            postings.setdefault(termino, []).append((i, tf))

    idf = {
        termino: float(np.log((n + 1) / (len(lista) + 1)) + 1)
        for termino, lista in postings.items()
    }
    vectores = [
        {termino: (1.0 + np.log(tf)) * idf[termino] for termino, tf in frecuencias.items()}
        for frecuencias in frecuencias_por_doc
    ]
    normas = [float(np.sqrt(sum(peso * peso for peso in vector.values()))) for vector in vectores]
    enlaces = {}
    for origen, doc in enumerate(documentos):
        productos = np.zeros(n, dtype=float)
        for termino, peso_origen in vectores[origen].items():
            for destino, _ in postings[termino]:
                if destino != origen:
                    productos[destino] += peso_origen * vectores[destino][termino]
        candidatos = [
            (float(productos[destino] / (normas[origen] * normas[destino])), destino)
            for destino in range(n)
            if destino != origen and productos[destino] > 0 and normas[origen] and normas[destino]
        ]
        candidatos.sort(key=lambda par: (-par[0], str(documentos[par[1]].get("id", ""))))
        enlaces[str(doc.get("id", ""))] = [
            str(documentos[destino].get("id", ""))
            for _, destino in candidatos[:cantidad]
        ]
    return enlaces


def obtener_motor_busqueda() -> dict:
    global _MOTOR_CACHE
    rutas = sorted(DOCUMENTS_DIR.glob("*.json"))
    firma = tuple((ruta.name, ruta.stat().st_mtime_ns, ruta.stat().st_size) for ruta in rutas)
    if _MOTOR_CACHE is not None and _MOTOR_CACHE.get("firma") == firma:
        return _MOTOR_CACHE
    documentos, errores = cargar_documentos()
    postings, frecuencias, palabras, longitudes, frecuencias_documento, tiempo_indice = construir_indice(documentos)
    pr, iteraciones, diferencia, colgantes = calcular_pagerank(documentos)
    _MOTOR_CACHE = {
        "firma": firma,
        "documentos": documentos,
        "errores": errores,
        "postings": postings,
        "frecuencias": frecuencias,
        "palabras": palabras,
        "longitudes": longitudes,
        "frecuencias_documento": frecuencias_documento,
        "tiempo_indice": tiempo_indice,
        "pagerank": pr,
        "pagerank_iteraciones": iteraciones,
        "pagerank_diferencia": diferencia,
        "pagerank_colgantes": colgantes,
    }
    return _MOTOR_CACHE


def rankear(terminos: list[str], frecuencias_documento: list[Counter], postings: dict,
            longitudes: list[int], pr: np.ndarray, metodo: str) -> tuple[list[int], float]:
    inicio = time.perf_counter()
    n = len(frecuencias_documento)
    if not n or not terminos:
        return [], time.perf_counter() - inicio
    promedio = sum(longitudes) / n or 1.0
    query_tf = Counter(terminos)
    tfidf_scores = np.zeros(n, dtype=float)
    tfidf_normas = np.zeros(n, dtype=float)
    query_norma = 0.0
    bm25_scores = np.zeros(n, dtype=float)
    k1, b = 1.5, 0.75
    for termino, qtf in query_tf.items():
        lista = postings.get(termino, [])
        df = len(lista)
        if not df:
            continue
        idf_tfidf = float(np.log((n + 1) / (df + 1)) + 1)
        peso_consulta = (1.0 + np.log(qtf)) * idf_tfidf
        query_norma += peso_consulta ** 2
        idf_bm25 = float(np.log(1.0 + (n - df + 0.5) / (df + 0.5)))
        for indice, tf in lista:
            peso_doc = (1.0 + np.log(tf)) * idf_tfidf
            tfidf_scores[indice] += peso_doc * peso_consulta
            tfidf_normas[indice] += peso_doc ** 2
            denominador = tf + k1 * (1.0 - b + b * longitudes[indice] / promedio)
            bm25_scores[indice] += idf_bm25 * (tf * (k1 + 1.0) / denominador) * (1.0 + np.log(qtf))
    tfidf_normas = np.sqrt(tfidf_normas) * (np.sqrt(query_norma) or 1.0)
    tfidf_scores = np.divide(tfidf_scores, tfidf_normas, out=np.zeros_like(tfidf_scores), where=tfidf_normas > 0)
    if metodo == "tfidf":
        scores = tfidf_scores
    elif metodo == "bm25":
        scores = bm25_scores
    elif metodo == "bm25_pagerank":
        candidatos = bm25_scores > 0
        if not np.any(candidatos):
            return [], time.perf_counter() - inicio
        max_bm25 = float(bm25_scores.max()) or 1.0
        max_pr = float(pr.max()) or 1.0
        scores = np.where(candidatos, 0.85 * bm25_scores / max_bm25 + 0.15 * pr / max_pr, 0.0)
    else:
        raise ValueError(f"Ranker desconocido: {metodo}")
    orden = np.argsort(-scores, kind="stable")
    ranking = [int(i) for i in orden if scores[i] > 0]
    return ranking, time.perf_counter() - inicio


def construir_consultas_demo(documentos: list[dict]) -> list[dict]:
    consultas = []
    clave_facultad = lambda doc: doc.get("facultad_id") or doc.get("facultad") or "corpus"
    facultades = sorted({clave_facultad(doc) for doc in documentos})
    for facultad_id in facultades:
        grupo = [doc for doc in documentos if clave_facultad(doc) == facultad_id]
        conteos = Counter(
            termino
            for doc in grupo
            for palabra in doc.get("palabras_clave", [])
            for termino in tokens_indexables(str(palabra))
            if len(termino) > 2
        )
        if conteos:
            consulta = " ".join(termino for termino, _ in conteos.most_common(2))
        else:
            titulos = Counter(
                termino for doc in grupo
                for termino in tokens_indexables(str(doc.get("titulo", "")))
                if len(termino) > 2
            )
            consulta = " ".join(termino for termino, _ in titulos.most_common(2))
        if not consulta:
            for doc in grupo:
                tokens = tokens_indexables(str(doc.get("texto", ""))[:3000])
                if tokens:
                    consulta = " ".join(tokens[:2])
                    break
        if consulta and grupo:
            consultas.append({
                "consulta": consulta,
                "facultad_id": facultad_id,
                "relevantes": {doc.get("id") for doc in grupo},
            })
    return consultas


def evaluar_rankers(documentos: list[dict], postings: dict, frecuencias_documento: list[Counter],
                    longitudes: list[int], pr: np.ndarray, k: int = 5) -> dict:
    consultas = construir_consultas_demo(documentos)
    metodos = ("bm25_pagerank",)
    acumulados = {
        metodo: {"precision": [], "precision_at_r": [], "recall": [], "f1": [], "ap": [], "latencia": [], "curvas": []}
        for metodo in metodos
    }
    etiquetas = {"bm25_pagerank": "BM25 + PageRank (85/15)"}
    for consulta in consultas:
        terminos = tokens_indexables(consulta["consulta"])
        relevantes = consulta["relevantes"]
        for metodo in metodos:
            ranking, segundos = rankear(terminos, frecuencias_documento, postings, longitudes, pr, metodo)
            ids = [documentos[i].get("id") for i in ranking]
            relevantes_encontrados = [id_doc in relevantes for id_doc in ids]
            hits_k = sum(relevantes_encontrados[:k])
            precision = hits_k / k
            precision_at_r = sum(relevantes_encontrados[:len(relevantes)]) / len(relevantes) if relevantes else None
            recall = hits_k / len(relevantes) if relevantes else 0.0
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            acumulados[metodo]["precision"].append(precision)
            acumulados[metodo]["precision_at_r"].append(precision_at_r)
            acumulados[metodo]["recall"].append(recall)
            acumulados[metodo]["f1"].append(f1)
            acumulados[metodo]["latencia"].append(segundos * 1000)
            suma_precision = 0.0
            vistos_relevantes = 0
            puntos_recall_precision = []
            for posicion, es_relevante in enumerate(relevantes_encontrados, start=1):
                if es_relevante:
                    vistos_relevantes += 1
                    suma_precision += vistos_relevantes / posicion
                if relevantes:
                    puntos_recall_precision.append((vistos_relevantes / len(relevantes), vistos_relevantes / posicion))
            ap = suma_precision / len(relevantes) if relevantes else 0.0
            acumulados[metodo]["ap"].append(ap)
            acumulados[metodo]["curvas"].append([
                max((precision_punto for recall_punto, precision_punto in puntos_recall_precision if recall_punto >= paso / 10), default=0.0)
                for paso in range(11)
            ])

    resultados = {}
    for metodo, valores in acumulados.items():
        promedio = lambda nombre: float(np.mean([valor for valor in valores[nombre] if valor is not None])) if any(
            valor is not None for valor in valores[nombre]
        ) else 0.0
        curva_media = [
            float(np.mean([curva[i] for curva in valores["curvas"]]))
            for i in range(11)
        ] if valores["curvas"] else [0.0] * 11
        resultados[metodo] = {
            "nombre": etiquetas[metodo], "precision_at_k": promedio("precision"),
            "precision_at_r": promedio("precision_at_r"),
            "recall_at_k": promedio("recall"), "f1_at_k": promedio("f1"),
            "map": promedio("ap"), "curva_11_puntos": curva_media,
        }
    return {
        "disponible": bool(consultas), "k": k, "numero_consultas": len(consultas),
        "metodo": "BM25 + PageRank (85/15)",
        "relevancia": "Documentos relevantes cuando su facultad coincide con la consulta; las consultas se generan desde palabras clave, título o texto.",
        "metodos": resultados,
        "eje_recall": [paso / 10 for paso in range(11)],
    }


def grupos_terminos_consulta(terminos: list[str]) -> list[set[str]]:
    return [
        {termino, termino + ("s" if termino[-1:] in "aeiou" else "es")}
        for termino in dict.fromkeys(terminos)
    ]


def evaluar_consulta_actual(documentos: list[dict], postings: dict, frecuencias_documento: list[Counter],
                            longitudes: list[int], pr: np.ndarray, consulta: str,
                            facultad_id: str = "") -> tuple[dict, list[int], set[str]]:
    terminos = list(dict.fromkeys(tokens_indexables(consulta)))
    grupos = grupos_terminos_consulta(terminos)
    terminos_rankeables = list(dict.fromkeys(
        variante for grupo in grupos for variante in grupo if variante in postings
    ))
    ranking, _ = rankear(terminos_rankeables, frecuencias_documento, postings, longitudes, pr, "bm25_pagerank")
    ranking = [
        i for i in ranking
        if (not facultad_id or documentos[i].get("facultad_id") == facultad_id)
        and all(any(frecuencias_documento[i].get(forma, 0) for forma in grupo) for grupo in grupos)
    ]

    facultad_scores: Counter = Counter()
    if facultad_id:
        facultades_relevantes = {facultad_id}
        fuente_relevancia = "facultad seleccionada"
    else:
        for documento in documentos:
            metadata = tokens_indexables(" ".join([
                str(documento.get("titulo", "")),
                str(documento.get("area_o_subtema", "")),
                " ".join(map(str, documento.get("palabras_clave", []))),
            ]))
            cuenta = Counter(metadata)
            coincidencias = sum(
                any(cuenta.get(forma, 0) for forma in grupo)
                for grupo in grupos
            )
            if coincidencias:
                facultad_scores[str(documento.get("facultad_id", ""))] += coincidencias
        if facultad_scores:
            maximo = max(facultad_scores.values())
            facultades_relevantes = {fid for fid, score in facultad_scores.items() if score == maximo}
            fuente_relevancia = "facultad asociada a título, área y palabras clave"
        elif ranking:
            facultades_relevantes = {str(documentos[ranking[0]].get("facultad_id", ""))}
            fuente_relevancia = "facultad del resultado mejor posicionado"
        else:
            facultades_relevantes = set()
            fuente_relevancia = "sin coincidencias de tema"

    relevantes = {
        str(documento.get("id")) for documento in documentos
        if str(documento.get("facultad_id", "")) in facultades_relevantes
        and (not facultad_id or documento.get("facultad_id") == facultad_id)
    }
    ids = [str(documentos[i].get("id")) for i in ranking]
    relevancia_encontrada = [documento_id in relevantes for documento_id in ids]
    k = len(ranking)
    hits = sum(relevancia_encontrada)
    precision = hits / k if k else 0.0
    cantidad_relevantes = len(relevantes)
    precision_at_r = (
        sum(relevancia_encontrada[:cantidad_relevantes]) / cantidad_relevantes
        if cantidad_relevantes else None
    )
    recall = hits / len(relevantes) if relevantes else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    candidatos = sum(
        1 for documento in documentos
        if not facultad_id or documento.get("facultad_id") == facultad_id
    )
    porcentaje_coleccion = 100.0 * k / candidatos if candidatos else 0.0
    vistos = 0
    suma_precision = 0.0
    puntos = []
    for posicion, es_relevante in enumerate(relevancia_encontrada, start=1):
        if es_relevante:
            vistos += 1
            suma_precision += vistos / posicion
        if relevantes:
            puntos.append((vistos / len(relevantes), vistos / posicion))
    map_score = suma_precision / len(relevantes) if relevantes else 0.0
    curva = [
        max((precision_punto for recall_punto, precision_punto in puntos if recall_punto >= paso / 10), default=0.0)
        for paso in range(11)
    ]
    evaluacion = {
        "disponible": bool(terminos), "k": k, "numero_resultados": k,
        "total_documentos": len(documentos), "documentos_candidatos": candidatos,
        "relevantes_recuperados": hits, "documentos_relevantes": cantidad_relevantes,
        "porcentaje_coleccion_recuperada": porcentaje_coleccion,
        "numero_consultas": 1, "metodo": "BM25 + PageRank (85/15)", "consulta": consulta,
        "facultades_relevantes": sorted(facultades_relevantes),
        "fuente_relevancia": fuente_relevancia,
        "metodos": {"bm25_pagerank": {
            "nombre": "BM25 + PageRank (85/15)", "precision_at_k": precision,
            "precision_at_r": precision_at_r,
            "recall_at_k": recall, "f1_at_k": f1, "map": map_score,
            "curva_11_puntos": curva,
        }},
        "eje_recall": [paso / 10 for paso in range(11)],
    }
    return evaluacion, ranking, relevantes


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/documentos/{documento_id}", include_in_schema=False)
def pagina_documento(documento_id: str) -> FileResponse:
    return FileResponse(STATIC_DIR / "documento.html")


@app.get("/api/estado")
def estado() -> dict[str, str | int]:
    documentos, errores = cargar_documentos()
    return {
        "proyecto": "Mini buscador BUAP",
        "documentos_json": len(documentos),
        "errores_carga": len(errores),
    }


@app.get("/api/metricas")
def metricas(
    q: str = Query(default="", max_length=200),
    facultad_id: str = Query(default="", max_length=80),
) -> dict[str, object]:
    motor = obtener_motor_busqueda()
    documentos = motor["documentos"]
    errores = motor["errores"]
    n = len(documentos)
    postings = motor["postings"]
    frecuencias = motor["frecuencias"]
    palabras = motor["palabras"]
    longitudes = motor["longitudes"]
    frecuencias_documento = motor["frecuencias_documento"]
    tiempo_indice = motor["tiempo_indice"]
    pr = motor["pagerank"]
    iteraciones = motor["pagerank_iteraciones"]
    diferencia = motor["pagerank_diferencia"]
    colgantes = motor["pagerank_colgantes"]
    if q.strip():
        evaluacion, _, _ = evaluar_consulta_actual(
            documentos, postings, frecuencias_documento, longitudes, pr, q, facultad_id
        )
    else:
        evaluacion = evaluar_rankers(documentos, postings, frecuencias_documento, longitudes, pr)
    top_pr = sorted(range(n), key=lambda i: pr[i], reverse=True)[:5]
    top_terminos = sorted(frecuencias, key=lambda termino: frecuencias[termino], reverse=True)[:5]
    tabla_terminos = []
    for termino in top_terminos:
        lista = postings[termino]
        df = len(lista)
        idf = float(np.log((n + 1) / (df + 1)) + 1) if n else 0.0
        ordenados = sorted(lista, key=lambda par: par[1], reverse=True)[:5]
        tabla_terminos.append({
            "termino": termino,
            "df": df,
            "idf": round(idf, 4),
            "tf_total": frecuencias[termino],
            "postings": [
                {"id": documentos[i].get("id", ""), "tf": tf}
                for i, tf in ordenados
            ],
        })
    docs_pr = [
        {"id": documentos[i].get("id", ""), "titulo": documentos[i].get("titulo", ""),
         "facultad": documentos[i].get("facultad", ""), "valor": round(float(pr[i]), 8)}
        for i in top_pr
    ]
    return {
        "documentos": n,
        "total_documentos": n,
        "facultades": len({doc.get("facultad_id") for doc in documentos}),
        "promedio_palabras": round(sum(palabras) / n, 1) if n else 0,
        "vocabulario": len(postings),
        "promedio_longitud_indice": round(sum(longitudes) / n, 1) if n else 0,
        "tiempo_indexacion_ms": round(tiempo_indice * 1000, 2),
        "pagerank": {
            "d": 0.85, "epsilon": 1e-10, "iteraciones": iteraciones,
            "diferencia_final": diferencia, "nodos_sin_salidas": colgantes,
            "top_documentos": docs_pr,
        },
        "terminos": tabla_terminos,
        "evaluacion": evaluacion,
        "errores_carga": errores,
    }


@app.get("/api/facultades")
def facultades() -> list[dict[str, str]]:
    return [{"id": id_facultad, "nombre": nombre} for id_facultad, nombre in FACULTADES]


@app.get("/api/documentos/{documento_id}")
def obtener_documento(documento_id: str) -> dict:
    documentos, _ = cargar_documentos()
    for documento in documentos:
        if documento.get("id") == documento_id:
            return documento
    raise HTTPException(status_code=404, detail="No se encontró el documento solicitado.")


@app.get("/api/documentos/{documento_id}/relacionados")
def documentos_relacionados(documento_id: str) -> dict[str, object]:
    documentos, _ = cargar_documentos()
    por_id = {documento.get("id"): documento for documento in documentos}
    actual = por_id.get(documento_id)
    if actual is None:
        raise HTTPException(status_code=404, detail="No se encontró el documento solicitado.")

    def resumen(documento: dict) -> dict[str, str]:
        return {
            "id": documento["id"],
            "titulo": documento["titulo"],
            "facultad": documento["facultad"],
        }

    def ids_enlazados(documento: dict) -> list[str]:
        enlaces = documento.get("enlaces", [])
        if not isinstance(enlaces, list):
            return []
        return list(dict.fromkeys(
            str(enlace_id) for enlace_id in enlaces
            if str(enlace_id) in por_id and str(enlace_id) != documento.get("id")
        ))

    salientes_ids = ids_enlazados(actual)
    relacionados_ids = list(salientes_ids)
    for documento in documentos:
        id_documento = str(documento.get("id", ""))
        if id_documento != documento_id and documento_id in ids_enlazados(documento) and id_documento not in relacionados_ids:
            relacionados_ids.append(id_documento)
    limite = 6
    return {
        "enlaces_relacionados": [resumen(por_id[enlace_id]) for enlace_id in relacionados_ids[:limite]],
        "total": len(relacionados_ids),
    }


@app.get("/api/buscar")
def buscar(
    q: str = Query(default="", max_length=200),
    facultad_id: str = Query(default="", max_length=80),
) -> dict[str, object]:
    inicio = time.perf_counter()
    motor = obtener_motor_busqueda()
    documentos = motor["documentos"]
    consulta = q.strip()
    terminos = tokens_indexables(consulta)
    evaluacion, ranking, _ = evaluar_consulta_actual(
        documentos,
        motor["postings"],
        motor["frecuencias_documento"],
        motor["longitudes"],
        motor["pagerank"],
        consulta,
        facultad_id,
    )
    filtrados = [doc for doc in documentos if not facultad_id or doc.get("facultad_id") == facultad_id]
    resultados = []
    grupos = grupos_terminos_consulta(list(dict.fromkeys(terminos)))
    for indice in ranking:
        doc = documentos[indice]
        frecuencias_doc = motor["frecuencias_documento"][indice]
        coincidencias_por_grupo = [
            max((frecuencias_doc.get(forma, 0) for forma in grupo), default=0)
            for grupo in grupos
        ]
        texto = str(doc.get("texto", ""))
        resultados.append({
            "id": doc["id"],
            "titulo": doc["titulo"],
            "facultad_id": doc["facultad_id"],
            "facultad": doc["facultad"],
            "area_o_subtema": doc.get("area_o_subtema", ""),
            "fragmento": texto[:360].strip() + ("…" if len(texto) > 360 else ""),
            "coincidencias": sum(coincidencias_por_grupo),
            "terminos_coincidentes": sum(valor > 0 for valor in coincidencias_por_grupo),
            "pagerank": float(motor["pagerank"][indice]),
        })

    return {
        "consulta": q,
        "total_documentos": len(documentos),
        "documentos_filtrados": len(filtrados),
        "resultados": resultados,
        "evaluacion": evaluacion,
        "tiempo_indexacion_ms": round(motor["tiempo_indice"] * 1000, 2),
        "tiempo_ms": round((time.perf_counter() - inicio) * 1000, 2),
        "errores_carga": motor["errores"],
        "mensaje": "" if resultados else "No se encontraron coincidencias en los documentos disponibles.",
    }
