"""Reconstruye los enlaces del corpus por similitud temática TF-IDF."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.main import generar_enlaces_tematicos

DIRECTORIO = Path(os.environ.get("BUAP_DOCUMENTS_DIR", ROOT / "data" / "prueba_wikipedia_estudiantil"))


def main() -> None:
    rutas = sorted(DIRECTORIO.glob("*.json"))
    documentos = [json.loads(ruta.read_text(encoding="utf-8")) for ruta in rutas]
    enlaces = generar_enlaces_tematicos(documentos, cantidad=3)
    for ruta, documento in zip(rutas, documentos):
        documento["enlaces"] = enlaces.get(str(documento.get("id", "")), [])
        ruta.write_text(json.dumps(documento, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Enlaces temáticos reconstruidos para {len(documentos)} documentos en {DIRECTORIO}")


if __name__ == "__main__":
    main()
