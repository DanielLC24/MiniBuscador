# Mini buscador BUAP

Buscador web local de documentos académicos organizado por facultad. Combina recuperación textual con BM25 y PageRank sobre un grafo dirigido de documentos. La interfaz permite buscar, filtrar por facultad, leer artículos y consultar métricas de recuperación.

## Funcionalidades

- Carga documentos JSON desde una carpeta configurable.
- Construye un índice invertido en memoria a partir del título, área, palabras clave y texto.
- Normaliza mayúsculas y acentos y filtra una lista de palabras comunes en español.
- Recupera documentos que contienen los términos significativos de la consulta y los ordena con BM25 + PageRank.
- Calcula PageRank sobre las relaciones del campo `enlaces`.
- Filtra resultados por facultad y muestra PageRank en cada resultado.
- Presenta el artículo completo y sus enlaces relacionados.
- Incluye un panel de métricas para la consulta actual.
- Sirve la interfaz y la API desde FastAPI; no requiere un proceso de compilación del frontend.

## Tecnologías

- Python 3.10 o posterior
- FastAPI
- Uvicorn
- NumPy
- HTML, CSS y JavaScript sin framework

Las dependencias de Python están declaradas en `requirements.txt`.

## Estructura del proyecto

```text
mini-buscador-buap/
├── app/
│   ├── main.py                 # API, búsqueda, índice invertido y PageRank
│   └── static/                 # Interfaz web
├── data/
│   ├── borradores/             # Borradores de documentos
│   ├── documentos/             # Corpus predeterminado (muestra pequeña)
│   ├── prueba_wikipedia/       # Corpus de artículos de Wikipedia
│   └── prueba_wikipedia_estudiantil/ # Corpus de 500 documentos
├── tools/
│   ├── importar_wikipedia_prueba.py
│   ├── importar_wikipedia_estudiantil.py
│   └── reconstruir_enlaces.py
├── requirements.txt
└── README.md
```

## Corpus incluido

El repositorio contiene tres carpetas de documentos:

| Carpeta | Contenido | Uso |
|---|---|---|
| `data/documentos/` | Muestra pequeña de documentos | Carpeta predeterminada si no se configura otra |
| `data/prueba_wikipedia_estudiantil/` | 500 artículos informativos, 20 asignados a cada una de 25 facultades, de aproximadamente 1,000 palabras | Corpus recomendado para ejecutar y demostrar el proyecto |
| `data/prueba_wikipedia/` | 500 artículos de Wikipedia usados en una versión previa | Corpus alternativo |

Los artículos de Wikipedia se descargaron mediante la API de MediaWiki. En el corpus estudiantil, la asignación a una facultad es una organización temática para este proyecto; no significa que el artículo sea una publicación oficial de la BUAP. Cada documento conserva su fuente en `procedencia`. Si redistribuyes los textos, conserva esa atribución y revisa las condiciones de reutilización de la fuente.

### Seleccionar el corpus

La carpeta activa se define mediante la variable de entorno `BUAP_DOCUMENTS_DIR`. Si no se establece, la aplicación usa `data/documentos/`.

PowerShell:

```powershell
$env:BUAP_DOCUMENTS_DIR = (Resolve-Path .\data\prueba_wikipedia_estudiantil).Path
```

Linux/macOS:

```bash
export BUAP_DOCUMENTS_DIR="$(pwd)/data/prueba_wikipedia_estudiantil"
```

## Instalación y ejecución

### Windows PowerShell

Desde la carpeta raíz del repositorio:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:BUAP_DOCUMENTS_DIR = (Resolve-Path .\data\prueba_wikipedia_estudiantil).Path
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Abre <http://127.0.0.1:8000>. El parámetro `--reload` reinicia el servidor cuando detecta cambios en archivos Python; para una ejecución normal puedes quitarlo.

Si PowerShell indica que el puerto 8000 ya está ocupado, detén el servidor anterior con `Ctrl+C` o selecciona otro puerto, por ejemplo `--port 8001`.

### Linux/macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export BUAP_DOCUMENTS_DIR="$(pwd)/data/prueba_wikipedia_estudiantil"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Después abre <http://127.0.0.1:8000>.

## Acceso desde otros equipos de una red local

Para permitir conexiones desde otros equipos de la misma red, ejecuta Uvicorn con `--host 0.0.0.0`:

```powershell
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

El otro equipo debe abrir `http://IP-LOCAL-DEL-SERVIDOR:8000`. Es posible que el firewall requiera permitir el puerto 8000. Algunas redes institucionales aíslan los dispositivos entre sí, así que el acceso depende de la configuración de la red del campus.

## Flujo de datos y arquitectura

1. FastAPI carga los archivos `.json` de la carpeta activa y comprueba que incluyan los campos requeridos.
2. El índice invertido registra cada término y los documentos donde aparece, junto con la frecuencia del término.
3. El grafo se construye con los identificadores listados en `enlaces`. Cada documento es un nodo y cada referencia válida es una arista dirigida.
4. PageRank se calcula una vez por versión del corpus y se guarda en memoria junto con el índice. Se reconstruyen cuando cambian los nombres, tamaños o fechas de modificación de los archivos JSON.
5. Al buscar, BM25 calcula la relevancia textual. El ranking combina BM25 normalizado (85 %) y PageRank normalizado (15 %). PageRank es global al corpus; BM25 depende de la consulta.
6. La interfaz muestra los resultados en ese orden, permite abrir el documento y consulta el endpoint de métricas para la búsqueda actual.

El cálculo de PageRank utiliza factor de amortiguamiento `d = 0.85`, tolerancia `eps = 1e-10` y hasta 1,000 iteraciones. Las referencias duplicadas se cuentan una sola vez; se ignoran autoenlaces y destinos que no existan en el corpus. Los nodos sin enlaces salientes distribuyen su masa de PageRank uniformemente.

### Búsqueda textual

La consulta y los campos indexados se convierten a minúsculas y se les quitan los acentos. Se eliminan palabras comunes en español según `STOPWORDS`. La búsqueda requiere que los términos significativos de la consulta estén presentes en el documento, contemplando una variante plural simple. BM25 usa `k1 = 1.5` y `b = 0.75`.

El código contiene un cálculo TF-IDF y una función para proponer enlaces temáticos por similitud TF-IDF. El ranking activo de resultados es BM25 + PageRank; TF-IDF no se compara como ranker en el panel actual.

### Formato de los documentos

Campos requeridos por el cargador: `id`, `titulo`, `facultad_id`, `facultad`, `texto` y `enlaces`. Los siguientes metadatos pueden incluirse para mejorar la exploración, la evaluación y la presentación:

```json
{
  "id": "wiki_estudio_001",
  "titulo": "Organización de empresas",
  "facultad_id": "administracion",
  "facultad": "Facultad de Administración",
  "area_o_subtema": "Información académica",
  "palabras_clave": ["organización", "empresas"],
  "texto": "Contenido del documento...",
  "enlaces": ["wiki_estudio_002", "wiki_estudio_019"],
  "procedencia": "Fuente y URL del artículo"
}
```

Los valores de `enlaces` deben ser IDs de otros documentos cargados. El grafo es dirigido: si A incluye a B en sus enlaces, eso representa A → B y no crea automáticamente B → A.

## Métricas

El panel calcula los indicadores para la consulta actual sobre el ranking BM25 + PageRank:

| Indicador | Procedimiento |
|---|---|
| Documentos totales | Cantidad de documentos válidos cargados |
| Documentos recuperados | Cantidad de resultados que devuelve la consulta tras aplicar el filtro |
| Relevantes recuperados | Resultados recuperados que pertenecen al conjunto marcado como relevante |
| Precisión | Relevantes recuperados / documentos recuperados |
| Precisión@R | Relevantes entre los primeros R resultados / R; R es el total de documentos identificados como relevantes |
| Recall (exhaustividad) | Relevantes recuperados / total de documentos identificados como relevantes |
| F1-score | Media armónica de precisión y recall |
| Porcentaje de colección recuperada | Documentos recuperados / documentos candidatos después del filtro × 100 |
| MAP | Promedio de la precisión acumulada en las posiciones relevantes |
| Tiempo de indexación | Tiempo reportado para construir el índice invertido |

El conjunto de relevancia se estima automáticamente con la facultad seleccionada o con las facultades cuyos títulos, áreas y palabras clave coinciden más con la consulta. Por tanto, estas métricas siguen las reglas de relevancia definidas por la aplicación; no provienen de juicios humanos evaluados documento por documento. Si `R = 0`, Precisión@R se presenta como `N/D` porque no hay denominador.

La curva Precisión–Recall se calcula con los resultados ordenados de la consulta actual. Si no hay una consulta escrita, la interfaz pide hacer una búsqueda antes de mostrar sus métricas.

## Endpoints de la API

FastAPI publica documentación interactiva en <http://127.0.0.1:8000/docs> mientras el servidor está activo.

| Método y ruta | Uso |
|---|---|
| `GET /api/estado` | Cantidad de JSON cargados y errores de lectura |
| `GET /api/facultades` | Lista de facultades para el filtro |
| `GET /api/buscar?q=salud` | Resultados, PageRank por documento, métricas de la consulta y latencia |
| `GET /api/metricas?q=salud` | Métricas de corpus, PageRank, vocabulario y evaluación de la consulta |
| `GET /api/documentos/{id}` | Documento JSON completo |
| `GET /api/documentos/{id}/relacionados` | Documentos enlazados directamente, entrantes o salientes |

Los endpoints `/api/buscar` y `/api/metricas` aceptan también el parámetro opcional `facultad_id`, por ejemplo `?q=salud&facultad_id=medicina`.

## Herramientas opcionales

Los siguientes scripts requieren conexión a Internet para consultar la API de Wikipedia:

```powershell
python .\tools\importar_wikipedia_estudiantil.py
```

Genera el corpus informativo de 500 artículos en `data/prueba_wikipedia_estudiantil/`. Para reconstruir los tres enlaces temáticos de cada documento:

```powershell
python .\tools\reconstruir_enlaces.py
```

Este último script sobrescribe el campo `enlaces` del corpus seleccionado por `BUAP_DOCUMENTS_DIR`; si la variable no está configurada, usa `data/prueba_wikipedia_estudiantil/`. Haz una copia de seguridad antes de ejecutarlo si quieres conservar enlaces previos.

El script `tools/importar_wikipedia_prueba.py` genera la colección alternativa en `data/prueba_wikipedia/`.

## Limitaciones conocidas

- El corpus debe estar en archivos JSON locales; la aplicación no rastrea sitios web durante una búsqueda.
- El grafo de PageRank usa IDs del campo `enlaces`, no extrae enlaces del texto.
- El puntaje PageRank no cambia por consulta; el puntaje BM25 y el conjunto de resultados sí dependen de ella.
- La combinación 85/15 y la regla automática de relevancia son parámetros del proyecto y pueden ajustarse para otros corpus.
- Las relaciones del corpus de Wikipedia se construyen para esta aplicación y no deben interpretarse como enlaces oficiales de la BUAP.

## Solución de problemas

- **`ModuleNotFoundError: No module named 'app'`:** ejecuta Uvicorn desde la carpeta raíz del proyecto, donde está el directorio `app/`.
- **Puerto ocupado (`WinError 10048`):** detén el servidor previo con `Ctrl+C` o usa otro puerto.
- **Servidor sin documentos:** configura `BUAP_DOCUMENTS_DIR` con una ruta que contenga archivos `.json` válidos y reinicia Uvicorn.
- **Cambios de interfaz no visibles:** recarga el navegador con `Ctrl+F5`.
- **Acceso desde otro equipo:** confirma que el servidor usa `--host 0.0.0.0`, que el firewall permite el puerto y que la red no bloquea conexiones entre dispositivos.
