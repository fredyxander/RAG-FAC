#!/usr/bin/env python
"""Valida estructura, integridad referencial y límites de la entrega."""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path

import faiss
from pypdf import PdfReader

REQUIRED_META = {"doc_id", "chunk_id", "fuente", "formato", "fenomeno", "posicion", "num_tokens", "texto"}


def load_results(path: Path, errors: list[str]) -> list[dict]:
    try:
        return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]
    except Exception as exc:
        errors.append(f"resultados.jsonl invalido: {exc}")
        return []


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("entrega", type=Path, nargs="?", default=Path("entrega"))
    args = parser.parse_args()
    root = args.entrega.resolve()
    errors: list[str] = []

    result_rows = load_results(root / "resultados.jsonl", errors)
    requested_chunks = {
        fragment.get("chunk_id")
        for row in result_rows
        for fragment in row.get("fragments", [])
        if fragment.get("chunk_id")
    }

    encoders = [path for path in (root / "base_vectorial").glob("encoder_*") if path.is_dir()]
    if not encoders:
        errors.append("No hay subcarpetas encoder_*")
    chunk_lookup: dict[str, tuple[str, str]] = {}
    known_docs: set[str] = set()

    for encoder in encoders:
        try:
            index = faiss.read_index(str(encoder / "index.faiss"))
        except Exception as exc:
            errors.append(f"{encoder.name}/index.faiss no carga: {exc}")
            continue

        line_count = 0
        seen_chunks: set[str] = set()
        previous_position: dict[str, int] = {}
        try:
            with (encoder / "metadata.jsonl").open(encoding="utf-8") as stream:
                for line_count, line in enumerate(stream, 1):
                    row = json.loads(line)
                    missing = REQUIRED_META - row.keys()
                    if missing:
                        errors.append(f"{encoder.name} linea {line_count}: faltan {sorted(missing)}")
                        break
                    chunk_id, doc_id = row["chunk_id"], row["doc_id"]
                    if chunk_id in seen_chunks:
                        errors.append(f"{encoder.name} linea {line_count}: chunk_id duplicado")
                        break
                    seen_chunks.add(chunk_id)
                    known_docs.add(doc_id)
                    if row["posicion"] != previous_position.get(doc_id, -1) + 1:
                        errors.append(f"{encoder.name} linea {line_count}: posicion no consecutiva para {doc_id}")
                        break
                    previous_position[doc_id] = row["posicion"]
                    words = len(row["texto"].split())
                    if row["fenomeno"] not in (1, 2, 3) or not 5 <= words <= 235 or not 1 <= row["num_tokens"] <= 500:
                        errors.append(f"{encoder.name} linea {line_count}: fenomeno, palabras o tokens fuera de rango")
                        break
                    if not row.get("idioma"):
                        errors.append(f"{encoder.name} linea {line_count}: falta idioma")
                        break
                    if chunk_id in requested_chunks:
                        chunk_lookup[chunk_id] = (doc_id, row["texto"])
        except Exception as exc:
            errors.append(f"{encoder.name}/metadata.jsonl invalido: {exc}")
        if index.ntotal != line_count:
            errors.append(f"{encoder.name}: ntotal={index.ntotal}, metadata={line_count}")

    if len(result_rows) != 50:
        errors.append(f"resultados.jsonl tiene {len(result_rows)} lineas, no 50")
    for number, row in enumerate(result_rows, 1):
        query_id = f"q{number:03d}"
        if row.get("query_id") != query_id:
            errors.append(f"linea {number}: query_id incorrecto")
        if len(row.get("documents", [])) != 3:
            errors.append(f"{query_id}: documentos != 3")
        if len(row.get("fragments", [])) != 10:
            errors.append(f"{query_id}: fragmentos != 10")
        for rank, document in enumerate(row.get("documents", []), 1):
            if document.get("rank") != rank or document.get("doc_id") not in known_docs:
                errors.append(f"{query_id} documento {rank}: rango/doc_id invalido")
        for rank, fragment in enumerate(row.get("fragments", []), 1):
            if fragment.get("rank") != rank or len(fragment.get("text", "").split()) > 250:
                errors.append(f"{query_id} fragmento {rank}: rango/texto invalido")
            expected = chunk_lookup.get(fragment.get("chunk_id"))
            if not expected or expected != (fragment.get("doc_id"), fragment.get("text")):
                errors.append(f"{query_id} fragmento {rank}: no coincide con metadata")

    for filename in ("generador.py", "informe_tecnico.pdf"):
        if not (root / filename).is_file():
            errors.append(f"Falta {filename}")
    try:
        source = (root / "generador.py").read_text(encoding="utf-8")
        ast.parse(source, filename=str(root / "generador.py"))
    except Exception as exc:
        errors.append(f"generador.py no compila: {exc}")
    try:
        pages = len(PdfReader(root / "informe_tecnico.pdf").pages)
        if pages > 8:
            errors.append(f"informe_tecnico.pdf tiene {pages} paginas")
    except Exception as exc:
        errors.append(f"informe_tecnico.pdf no abre: {exc}")

    if errors:
        print("VALIDACION FALLIDA")
        print("\n".join(f"- {error}" for error in errors))
        raise SystemExit(1)
    print(f"VALIDACION OK: {len(encoders)} encoder(s), {len(result_rows)} consultas")


if __name__ == "__main__":
    main()
