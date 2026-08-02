#!/usr/bin/env python
"""Pipeline reproducible de ingesta e indexacion para CODEFEST AD ASTRA 2026.

Etapas:
  extract  -> manifiesto, documentos normalizados y chunks JSONL
  index    -> embeddings E5 normalizados, IndexFlatIP y metadata JSONL
  all      -> ambas etapas
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import math
import os
import re
import shutil
import unicodedata
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CORPUS = ROOT / "CORPUS CODEFEST AD ASTRA 2026"
DEFAULT_WORK = ROOT / "work"
DEFAULT_OUT = ROOT / "entrega" / "base_vectorial" / "encoder_multilingual-e5-base"
MODEL_NAME = "intfloat/multilingual-e5-base"
SKIP_NAMES = {".DS_Store", "Extracto_Preguntas_50_v2.pdf", "Indice_Datos_Codefest.xlsx"}
SUPPORTED = {".pdf", ".json", ".csv", ".xlsx", ".txt", ".html", ".htm", ".md", ".pbf", ".jpg", ".jpeg", ".png", ".avif"}
_OCR_ENGINE = None
JSON_METADATA_KEYS = {"url", "date", "fecha", "authors", "author", "tags", "language", "idioma"}


def json_dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def phenomenon(path: Path, corpus: Path) -> int:
    top = path.relative_to(corpus).parts[0]
    match = re.match(r"F([123])_", top)
    if not match:
        raise ValueError(f"No se pudo inferir fenomeno: {path}")
    return int(match.group(1))


def stable_doc_id(path: Path, corpus: Path) -> str:
    rel = path.relative_to(corpus).as_posix()
    digest = hashlib.sha1(rel.encode("utf-8")).hexdigest()[:12].upper()
    return f"DOC-F{phenomenon(path, corpus)}-{digest}"


def load_inventory(corpus: Path) -> list[tuple[Path, str]]:
    """Lee el inventario oficial y conserva sus 1.826 DOC_ID."""
    import openpyxl
    book = openpyxl.load_workbook(corpus / "Indice_Datos_Codefest.xlsx", read_only=True, data_only=True)
    ws = book["Inventario de Archivos"]
    headers = [str(v) for v in next(ws.iter_rows(min_row=1, max_row=1, values_only=True))]
    idx = {name: i for i, name in enumerate(headers)}
    records: list[tuple[Path, str]] = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        name, folder, doc_id = row[idx["Nombre estandarizado"]], row[idx["Carpeta"]], row[idx["DOC_ID"]]
        if name and folder and doc_id:
            records.append((corpus / Path(str(folder).replace("/", os.sep)) / str(name), str(doc_id)))
    book.close()
    return records


def clean_text(text: str) -> str:
    """Limpieza conservadora: Unicode, espacios y artefactos de extraccion."""
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\u00ad", "")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", text)
    text = re.sub(r"(?<=\w)-\n(?=\w)", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def detect_language(text: str) -> str:
    """Detecta el idioma de forma determinista; devuelve und sin señal suficiente."""
    sample = re.sub(r"https?://\S+|\d+", " ", text)[:20000]
    if len(re.findall(r"[A-Za-zÀ-ÿ]", sample)) < 40:
        return "und"
    try:
        from langdetect import DetectorFactory, detect
        DetectorFactory.seed = 0
        return detect(sample)
    except Exception:
        return "und"


def get_ocr_engine():
    """Carga OCR local una vez por proceso mediante la ruta CPU portable."""
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _OCR_ENGINE = RapidOCR()
        except Exception:
            _OCR_ENGINE = False
    return _OCR_ENGINE


def ocr_array(image: Any, min_confidence: float = 0.35) -> tuple[str, float]:
    engine = get_ocr_engine()
    if not engine:
        return "", 0.0
    result, _ = engine(image)
    accepted = [(clean_text(str(item[1])), float(item[2])) for item in (result or [])
                if len(item) > 2 and float(item[2]) >= min_confidence]
    accepted = [(value, score) for value, score in accepted if value]
    if not accepted:
        return "", 0.0
    return "\n".join(value for value, _ in accepted), sum(score for _, score in accepted) / len(accepted)


def scalar_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (str, int, float)):
        return str(value)
    return ""


def flatten_json(obj: Any, prefix: str = "", skip_keys: set[str] | None = None) -> list[str]:
    """Convierte JSON heterogeneo en lineas legibles sin inventar contenido."""
    lines: list[str] = []
    if isinstance(obj, dict):
        preferred = ["title", "titulo", "date", "fecha", "authors", "excerpt", "summary", "body_text", "content", "text", "body_paragraphs"]
        skip = {"html", "raw_html"} | (skip_keys or set())
        keys = [k for k in preferred if k in obj and k not in skip] + [k for k in obj if k not in preferred and k not in skip]
        for key in keys:
            value = obj[key]
            label = str(key).replace("_", " ").strip()
            if isinstance(value, (dict, list)):
                nested = flatten_json(value, f"{prefix}{label}: ")
                lines.extend(nested)
            else:
                val = scalar_text(value).strip()
                if val:
                    lines.append(f"{prefix}{label}: {val}" if key not in {"body_text", "content", "text"} else val)
    elif isinstance(obj, list):
        for item in obj:
            lines.extend(flatten_json(item, prefix))
    else:
        val = scalar_text(obj).strip()
        if val:
            lines.append(f"{prefix}{val}")
    return lines


def extract_pdf(path: Path) -> tuple[str, dict[str, Any]]:
    import fitz
    import numpy as np
    pages: list[list[dict[str, Any]]] = []
    ocr_page_count = 0
    with fitz.open(path) as doc:
        for page in doc:
            blocks = page.get_text("blocks", sort=True)
            page_blocks = [
                {"text": clean_text(re.sub(r"\s*\n\s*", " ", str(b[4]))),
                 "y0": float(b[1]), "y1": float(b[3]), "height": float(page.rect.height)}
                for b in blocks if len(b) > 4 and clean_text(str(b[4]))
            ]
            if sum(len(item["text"].split()) for item in page_blocks) < 8:
                pix = page.get_pixmap(matrix=fitz.Matrix(1.3, 1.3), colorspace=fitz.csRGB, alpha=False)
                image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                ocr_text, confidence = ocr_array(image)
                if ocr_text:
                    page_blocks = [{"text": ocr_text, "y0": 0.0, "y1": float(page.rect.height),
                                    "height": float(page.rect.height), "ocr_confidence": confidence}]
                    ocr_page_count += 1
            pages.append(page_blocks)

        candidates: dict[str, int] = {}
        for page_blocks in pages:
            for item in page_blocks:
                margin = item["y1"] <= item["height"] * .10 or item["y0"] >= item["height"] * .90
                value = item["text"].strip()
                if margin and len(value) <= 180 and len(value.split()) <= 24:
                    key = re.sub(r"\d+", "#", value.casefold())
                    candidates[key] = candidates.get(key, 0) + 1
        threshold = max(3, math.ceil(max(1, doc.page_count) * .25))
        repeated = {key for key, count in candidates.items() if count >= threshold}
        removed = 0
        page_texts: list[str] = []
        page_number = re.compile(r"^(?:p[aá]gina\s+)?\d+(?:\s*(?:/|de)\s*\d+)?$", re.I)
        for page_blocks in pages:
            kept: list[str] = []
            for item in page_blocks:
                value = item["text"].strip()
                key = re.sub(r"\d+", "#", value.casefold())
                margin = item["y1"] <= item["height"] * .10 or item["y0"] >= item["height"] * .90
                if margin and (key in repeated or page_number.fullmatch(value)):
                    removed += 1
                else:
                    kept.append(value)
            page_texts.append("\n\n".join(kept))
        meta = {"num_pages": doc.page_count, "title": (doc.metadata or {}).get("title", ""),
                "ocr_pages": ocr_page_count, "boilerplate_blocks_removed": removed}
    return clean_text("\n\n".join(page_texts)), meta


def extract_json(path: Path) -> tuple[str, dict[str, Any]]:
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            obj = json.loads(path.read_text(encoding=enc))
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("JSON sin codificacion compatible")
    meta: dict[str, Any] = {}
    if isinstance(obj, dict):
        for key in JSON_METADATA_KEYS | {"title", "titulo"}:
            if key in obj and isinstance(obj[key], (str, int, float, list)):
                meta[key] = obj[key]
        lines = flatten_json(obj, skip_keys=JSON_METADATA_KEYS)
    else:
        lines = flatten_json(obj)
    return clean_text("\n\n".join(lines)), meta


def extract_csv(path: Path) -> tuple[str, dict[str, Any]]:
    raw = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            pass
    if text is None:
        text = raw.decode("utf-8", errors="replace")
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(text.splitlines(), dialect)
    rows = list(reader)
    if not rows:
        return "", {"rows": 0}
    headers = [clean_text(x) or f"columna_{i+1}" for i, x in enumerate(rows[0])]
    lines = [path.stem.replace("_", " ") + "."]
    for row in rows[1:]:
        fields = [f"{headers[i]}: {clean_text(str(v))}" for i, v in enumerate(row[:len(headers)]) if clean_text(str(v))]
        if fields:
            lines.append("; ".join(fields) + ".")
    return clean_text("\n".join(lines)), {"rows": max(0, len(rows) - 1), "columns": len(headers),
                                           "unidad_fragmentacion": "fila"}


def extract_xlsx(path: Path) -> tuple[str, dict[str, Any]]:
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    lines: list[str] = []
    total_rows = 0
    for ws in wb.worksheets:
        rows = ws.iter_rows(values_only=True)
        first = next(rows, None)
        if first is None:
            continue
        headers = [clean_text(str(v)) if v is not None else f"columna_{i+1}" for i, v in enumerate(first)]
        lines.append(f"Hoja {ws.title}.")
        for row in rows:
            fields = [f"{headers[i]}: {v}" for i, v in enumerate(row[:len(headers)]) if v not in (None, "")]
            if fields:
                lines.append("; ".join(fields) + ".")
                total_rows += 1
    wb.close()
    return clean_text("\n".join(lines)), {"rows": total_rows, "sheets": len(wb.sheetnames),
                                           "unidad_fragmentacion": "fila"}


def extract_pbf(path: Path) -> tuple[str, dict[str, Any]]:
    # Los .pbf provistos son teselas Mapbox Vector Tile, no extractos OSM PBF.
    import mapbox_vector_tile
    layers = mapbox_vector_tile.decode(path.read_bytes())
    lines: list[str] = []
    count = 0
    duplicates = 0
    seen: set[str] = set()
    for layer_name, layer in layers.items():
        for feature in layer.get("features", []):
            props = feature.get("properties") or {}
            geometry_obj = feature.get("geometry") or {}
            signature = json.dumps([layer_name, props, geometry_obj], ensure_ascii=False, sort_keys=True, default=str)
            if signature in seen:
                duplicates += 1
                continue
            seen.add(signature)
            count += 1
            geometry = geometry_obj.get("type", "geometria")
            details = "; ".join(f"{k}: {v}" for k, v in props.items() if v not in (None, ""))
            lines.append(f"Capa {layer_name}; {geometry}" + (f"; {details}." if details else "."))
    intro = f"Mapa {path.stem.replace('_', ' ')}."
    return clean_text(intro + "\n" + "\n".join(lines)), {
        "features": count, "duplicates_removed": duplicates, "layers": len(layers)
    }


def extract_image(path: Path) -> tuple[str, dict[str, Any]]:
    import numpy as np
    from PIL import Image
    try:
        image = np.asarray(Image.open(path).convert("RGB"))
        text, confidence = ocr_array(image)
    except Exception:
        text, confidence = "", 0.0
    return clean_text(text), {"ocr": bool(text.strip()), "ocr_confidence": round(confidence, 4)}


def extract_html(raw: str) -> str:
    """Elimina contenido no visible y conserva saltos en elementos estructurales."""
    raw = re.sub(r"<!--[\s\S]*?-->", " ", raw)
    raw = re.sub(r"<(script|style|noscript|svg|nav|footer|aside)\b[\s\S]*?</\1>", " ", raw, flags=re.I)
    raw = re.sub(r"</?(?:h[1-6]|p|li|section|article|main|header|div|br)\b[^>]*>", "\n", raw, flags=re.I)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return html.unescape(raw)


def extract_one(path: Path, corpus: Path, official_doc_id: str | None = None) -> dict[str, Any]:
    ext = path.suffix.lower()
    extractors = {
        ".pdf": extract_pdf, ".json": extract_json, ".csv": extract_csv,
        ".xlsx": extract_xlsx, ".pbf": extract_pbf,
        ".jpg": extract_image, ".jpeg": extract_image, ".png": extract_image, ".avif": extract_image,
    }
    if ext in {".txt", ".html", ".htm", ".md"}:
        raw = path.read_text(encoding="utf-8", errors="replace")
        if ext in {".html", ".htm"}:
            raw = extract_html(raw)
        text, extra = clean_text(raw), {
            "unidad_fragmentacion": "estructura" if ext in {".html", ".htm", ".md"} else "texto"
        }
    else:
        text, extra = extractors[ext](path)
    rel = path.relative_to(corpus).as_posix()
    source_stat = path.stat()
    document_metadata = {k: v for k, v in extra.items() if k in JSON_METADATA_KEYS | {
        "title", "titulo", "ocr", "ocr_confidence", "ocr_pages",
        "boilerplate_blocks_removed", "duplicates_removed"
    }}
    return {
        "doc_id": official_doc_id or stable_doc_id(path, corpus), "fuente": path.name, "formato": ext.lstrip("."),
        "fenomeno": phenomenon(path, corpus), "ruta_relativa": rel, "texto": text,
        "idioma": detect_language(text), "metadata_documento": document_metadata,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "source_size": source_stat.st_size, "source_mtime_ns": source_stat.st_mtime_ns, **extra,
    }


SENTENCE_RE = re.compile(r"(?<=[.!?\u2026])(?:[\"'\u201d\u2019\)\]]*)\s+(?=(?:[\"'\u201c\u2018\(\[]*)[A-Z\u00c0-\u00de\u00bf\u00a1\d])")


def sentences(text: str) -> list[str]:
    units: list[str] = []
    for para in re.split(r"\n+", text):
        para = para.strip()
        if not para:
            continue
        parts = SENTENCE_RE.split(para)
        units.extend(p.strip() for p in parts if p.strip())
    return units


def make_chunks(text: str, target_words: int = 190, max_words: int = 235, overlap_sentences: int = 1) -> list[str]:
    raw_sents = sentences(text)
    sents: list[str] = []
    for sent in raw_sents:
        if len(sent.split()) <= max_words:
            sents.append(sent); continue
        # Filas tabulares verbalizadas: cada campo separado por ';' es una frase autosuficiente.
        fields = [x.strip() for x in re.split(r";\s+", sent) if x.strip()]
        if len(fields) > 1:
            group: list[str] = []; count = 0
            for field in fields:
                n = len(field.split())
                if n > max_words:  # no existe un limite lingüístico seguro dentro del campo
                    continue
                if group and count + n > max_words:
                    sents.append("; ".join(group))
                    group, count = [], 0
                group.append(field); count += n
            if group:
                sents.append("; ".join(group))
        # Una oración indivisible > max_words se omite para no cortarla ni exceder el encoder.
    chunks: list[str] = []
    current: list[str] = []
    words = 0
    for sent in sents:
        n = len(sent.split())
        if current and words + n > max_words:
            chunks.append(" ".join(current))
            current = current[-overlap_sentences:] if overlap_sentences else []
            words = sum(len(x.split()) for x in current)
            if words + n > max_words:
                current, words = [], 0
        current.append(sent); words += n
        if words >= target_words:
            chunks.append(" ".join(current))
            current = current[-overlap_sentences:] if overlap_sentences else []
            words = sum(len(x.split()) for x in current)
    if current:
        candidate = " ".join(current)
        if not chunks or candidate != chunks[-1]:
            chunks.append(candidate)
    return [c for c in chunks if len(c.split()) >= 5]


def make_token_chunks(text: str, tokenizer: Any, target_tokens: int = 400, max_tokens: int = 500,
                      target_words: int = 190, max_words: int = 235) -> list[tuple[str, int]]:
    """Chunking exacto respecto al encoder; nunca excede max_tokens."""
    def batch_counts(items: list[str]) -> list[int]:
        out: list[int] = []
        for start in range(0, len(items), 512):
            encoded = tokenizer(items[start:start+512], add_special_tokens=True, truncation=False, padding=False)
            out.extend(len(ids) for ids in encoded["input_ids"])
        return out

    raw = sentences(text); raw_counts = batch_counts(raw) if raw else []
    units: list[str] = []
    for sent, sent_n in zip(raw, raw_counts):
        if sent_n <= max_tokens and len(sent.split()) <= max_words:
            units.append(sent); continue
        fields = [x.strip() for x in re.split(r";\s+", sent) if x.strip()]
        if len(fields) <= 1: continue
        field_counts = batch_counts(fields); group: list[str] = []; approx = 2; approx_words = 0
        for field, field_n in zip(fields, field_counts):
            field_words = len(field.split())
            if field_n > max_tokens or field_words > max_words: continue
            content_n = max(1, field_n - 2)
            if group and (approx + content_n > max_tokens - 10 or approx_words + field_words > max_words):
                units.append("; ".join(group)); group, approx, approx_words = [], 2, 0
            group.append(field); approx += content_n; approx_words += field_words
        if group: units.append("; ".join(group))

    unit_counts = batch_counts(units) if units else []
    chunks: list[tuple[str, int]] = []
    def emit(group: list[str]) -> None:
        if not group: return
        value = " ".join(group); n = len(tokenizer.encode(value, add_special_tokens=True, truncation=False))
        if n <= max_tokens and len(value.split()) <= max_words:
            if not chunks or value != chunks[-1][0]: chunks.append((value, n))
            return
        if len(group) == 1: return
        mid = len(group) // 2; emit(group[:mid]); emit(group[mid:])

    current: list[str] = []; approx = 2; approx_words = 0
    for i, (unit, unit_n) in enumerate(zip(units, unit_counts)):
        content_n = max(1, unit_n - 2); unit_words = len(unit.split())
        if current and (approx + content_n > max_tokens - 10 or approx_words + unit_words > max_words):
            emit(current)
            current = current[-1:]
            approx = 2 + (max(1, unit_counts[i-1] - 2) if current and i > 0 else 0)
            approx_words = len(current[0].split()) if current else 0
        current.append(unit); approx += content_n; approx_words += unit_words
        if approx >= target_tokens or approx_words >= target_words:
            emit(current); current = current[-1:]; approx = 2 + content_n; approx_words = unit_words
    emit(current)
    return [(t, n) for t, n in chunks if 5 <= len(t.split()) <= max_words and n <= max_tokens]


def fragmentation_units(doc: dict[str, Any]) -> list[str]:
    """Devuelve unidades indivisibles cuando el formato aporta estructura explícita."""
    if doc.get("unidad_fragmentacion") != "fila":
        return [doc["texto"]]
    units: list[str] = []
    sheet = ""
    for index, line in enumerate(doc["texto"].splitlines()):
        line = line.strip()
        if not line:
            continue
        if line.startswith("Hoja "):
            sheet = line.rstrip(".")
            continue
        if index == 0 and ":" not in line:
            continue
        units.append(f"{sheet}. {line}" if sheet else line)
    return units


def chunk_metadata(doc: dict[str, Any], text: str, position: int, num_tokens: int) -> dict[str, Any]:
    item = {k: doc[k] for k in ("doc_id", "fuente", "formato", "fenomeno", "idioma")}
    item.update({
        "chunk_id": f'{doc["doc_id"]}-CHUNK-{position:05d}',
        "posicion": position,
        "num_tokens": num_tokens,
        "texto": text,
        "ruta_relativa": doc["ruta_relativa"],
        "metadata_documento": doc.get("metadata_documento", {}),
    })
    return item


def rechunk_with_tokenizer(cache: Path, model_name: str) -> None:
    from sentence_transformers import SentenceTransformer
    tokenizer = SentenceTransformer(model_name, device="cpu").tokenizer
    summary = json.loads((cache / "summary.json").read_text(encoding="utf-8"))
    total_documents = summary["documentos_extraidos"]
    documents = (json.loads(x) for x in (cache / "documents.jsonl").open(encoding="utf-8"))
    temp = cache / "chunks.tokenized.jsonl"; count = 0; indexed_docs = 0
    with temp.open("w", encoding="utf-8", newline="\n") as fh:
        for di, doc in enumerate(documents, 1):
            position = 0
            for unit in fragmentation_units(doc):
                for text_chunk, n_tokens in make_token_chunks(unit, tokenizer):
                    fh.write(json_dump(chunk_metadata(doc, text_chunk, position, n_tokens)) + "\n")
                    count += 1; position += 1
            if position:
                indexed_docs += 1
            if di % 100 == 0: print(f"Rechunk {di}/{total_documents}", flush=True)
    temp.replace(cache / "chunks.jsonl")
    summary.update({"chunks": count, "documentos_indexados": indexed_docs})
    (cache / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Chunks tokenizados: {count}", flush=True)


def extraction_cache_path(directory: Path, path: Path, corpus: Path) -> Path:
    relative = path.relative_to(corpus).as_posix()
    return directory / f"{hashlib.sha1(relative.encode('utf-8')).hexdigest()}.json"


def valid_cached_result(value: dict[str, Any], path: Path, corpus: Path) -> bool:
    try:
        source_stat = path.stat()
        return (
            value["ruta_relativa"] == path.relative_to(corpus).as_posix()
            and value["source_size"] == source_stat.st_size
            and value["source_mtime_ns"] == source_stat.st_mtime_ns
        )
    except (KeyError, OSError):
        return False


def write_checkpoint(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json_dump(value), encoding="utf-8")
    temporary.replace(path)


def run_extract(corpus: Path, work: Path, workers: int) -> None:
    cache = work / "cache"; cache.mkdir(parents=True, exist_ok=True)
    checkpoints = cache / "documents"; checkpoints.mkdir(exist_ok=True)
    inventory = load_inventory(corpus)
    paths = sorted(((p, doc_id) for p, doc_id in inventory if p.suffix.lower() in SUPPORTED), key=lambda x: x[0].as_posix())
    errors: list[dict[str, str]] = []
    docs: dict[str, dict[str, Any]] = {}
    pending: list[tuple[Path, str]] = []
    for path, doc_id in paths:
        if not path.exists():
            errors.append({"ruta": str(path), "error": "archivo del inventario no encontrado"})
            continue
        checkpoint = extraction_cache_path(checkpoints, path, corpus)
        try:
            cached = json.loads(checkpoint.read_text(encoding="utf-8")) if checkpoint.exists() else None
        except (OSError, json.JSONDecodeError):
            cached = None
        if cached and valid_cached_result(cached, path, corpus):
            if cached.get("status") == "ok":
                doc = cached["document"]; docs[doc["ruta_relativa"]] = doc
            elif cached.get("error") == "texto vacio":
                errors.append({"ruta": str(path), "error": cached.get("error", "texto vacio")})
            else:
                pending.append((path, doc_id))
        else:
            pending.append((path, doc_id))
    print(f"Inventario {len(paths)}; cache {len(paths) - len(pending)}; pendientes {len(pending)}; workers {workers}", flush=True)

    def save_document(path: Path, document: dict[str, Any]) -> None:
        base = {
            "ruta_relativa": path.relative_to(corpus).as_posix(), "source_size": path.stat().st_size,
            "source_mtime_ns": path.stat().st_mtime_ns,
        }
        if document["texto"].strip():
            docs[document["ruta_relativa"]] = document
            value = {**base, "status": "ok", "document": document}
        else:
            errors.append({"ruta": str(path), "error": "texto vacio"})
            value = {**base, "status": "error", "error": "texto vacio"}
        write_checkpoint(extraction_cache_path(checkpoints, path, corpus), value)

    def save_error(path: Path, exc: Exception) -> None:
        errors.append({"ruta": str(path), "error": repr(exc)})

    if workers == 1:
        for i, (path, doc_id) in enumerate(pending, 1):
            try:
                save_document(path, extract_one(path, corpus, doc_id))
            except Exception as exc:
                save_error(path, exc)
            if i % 25 == 0: print(f"  nuevos {i}/{len(pending)}", flush=True)
        return write_extraction_cache(cache, docs, errors, len(paths))

    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(extract_one, path, corpus, doc_id): path for path, doc_id in pending}
        for i, future in enumerate(as_completed(futures), 1):
            path = futures[future]
            try:
                save_document(path, future.result())
            except Exception as exc:
                save_error(path, exc)
            if i % 25 == 0: print(f"  nuevos {i}/{len(pending)}", flush=True)
    write_extraction_cache(cache, docs, errors, len(paths))


def write_extraction_cache(cache: Path, docs: dict[str, dict[str, Any]], errors: list[dict[str, str]], total_paths: int) -> None:
    ordered = [docs[k] for k in sorted(docs)]
    indexed_docs = 0
    with (cache / "documents.jsonl").open("w", encoding="utf-8", newline="\n") as fdocs, (cache / "chunks.jsonl").open("w", encoding="utf-8", newline="\n") as fchunks:
        total_chunks = 0
        for doc in ordered:
            fdocs.write(json_dump(doc) + "\n")
            position = 0
            for unit in fragmentation_units(doc):
                for text in make_chunks(unit):
                    fchunks.write(json_dump(chunk_metadata(doc, text, position, 0)) + "\n")
                    total_chunks += 1; position += 1
            if position:
                indexed_docs += 1
    (cache / "errors.jsonl").write_text("".join(json_dump(e) + "\n" for e in errors), encoding="utf-8")
    summary = {
        "archivos_encontrados": total_paths,
        "documentos_extraidos": len(ordered),
        "documentos_indexados": indexed_docs,
        "errores": len(errors),
        "chunks": total_chunks,
        "paginas_ocr": sum(int(doc.get("ocr_pages", 0)) for doc in ordered),
        "imagenes_con_ocr": sum(1 for doc in ordered if doc.get("formato") in {"jpg", "jpeg", "png", "avif"} and doc.get("ocr")),
        "bloques_repetitivos_eliminados": sum(int(doc.get("boilerplate_blocks_removed", 0)) for doc in ordered),
        "duplicados_pbf_eliminados": sum(int(doc.get("duplicates_removed", 0)) for doc in ordered),
    }
    (cache / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)


def run_index(work: Path, out: Path, model_name: str, batch_size: int, device: str | None) -> None:
    import faiss
    import numpy as np
    from sentence_transformers import SentenceTransformer
    chunks_path = work / "cache" / "chunks.jsonl"
    if not chunks_path.exists(): raise FileNotFoundError(f"Falta {chunks_path}; ejecute extract primero")
    chunk_count = sum(1 for line in chunks_path.open(encoding="utf-8") if line.strip())
    if not chunk_count: raise RuntimeError("No hay chunks para indexar")
    model = SentenceTransformer(model_name, device=device)
    out.mkdir(parents=True, exist_ok=True)
    mmap_path = work / "cache" / "embeddings.f32"
    dim = model.get_embedding_dimension()
    vectors = np.memmap(mmap_path, mode="w+", dtype="float32", shape=(chunk_count, dim))
    batch: list[str] = []; start = 0
    with chunks_path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            batch.append("passage: " + json.loads(line)["texto"])
            if len(batch) < batch_size:
                continue
            end = start + len(batch)
            emb = model.encode(batch, batch_size=batch_size, convert_to_numpy=True, normalize_embeddings=True,
                               show_progress_bar=False)
            vectors[start:end] = emb.astype("float32")
            start = end; batch = []
            if start % (batch_size * 20) == 0: print(f"Embeddings {start}/{chunk_count}", flush=True)
    if batch:
        end = start + len(batch)
        emb = model.encode(batch, batch_size=batch_size, convert_to_numpy=True, normalize_embeddings=True,
                           show_progress_bar=False)
        vectors[start:end] = emb.astype("float32")
        start = end
    if start != chunk_count:
        raise RuntimeError(f"Se codificaron {start} chunks de {chunk_count}")
    vectors.flush()
    index = faiss.IndexFlatIP(dim)
    index.add(np.asarray(vectors))
    temporary_index = out / "index.faiss.tmp"
    temporary_metadata = out / "metadata.jsonl.tmp"
    temporary_config = out / "config.json.tmp"
    faiss.write_index(index, str(temporary_index))
    shutil.copyfile(chunks_path, temporary_metadata)
    config = {"model": model_name, "dimension": dim, "index_type": "IndexFlatIP", "normalized": True,
              "passage_prefix": "passage: ", "query_prefix": "query: ", "chunks": chunk_count}
    temporary_config.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    if faiss.read_index(str(temporary_index)).ntotal != chunk_count:
        raise RuntimeError("El índice temporal no conserva todos los vectores")
    os.replace(temporary_index, out / "index.faiss")
    os.replace(temporary_metadata, out / "metadata.jsonl")
    os.replace(temporary_config, out / "config.json")
    print(json.dumps(config, ensure_ascii=False), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["extract", "rechunk", "rechunk-tokens", "index", "all"])
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--work", type=Path, default=DEFAULT_WORK)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--model", default=MODEL_NAME)
    ap.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4))
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--device", choices=["cuda", "cpu"], default=None)
    args = ap.parse_args()
    if args.stage in {"extract", "all"}: run_extract(args.corpus.resolve(), args.work.resolve(), args.workers)
    if args.stage == "all": rechunk_with_tokenizer(args.work.resolve() / "cache", args.model)
    if args.stage == "rechunk":
        cache = args.work.resolve() / "cache"
        docs = {d["ruta_relativa"]: d for d in (json.loads(x) for x in (cache / "documents.jsonl").open(encoding="utf-8"))}
        errors = [json.loads(x) for x in (cache / "errors.jsonl").open(encoding="utf-8") if x.strip()]
        write_extraction_cache(cache, docs, errors, len(docs) + len(errors))
    if args.stage == "rechunk-tokens": rechunk_with_tokenizer(args.work.resolve() / "cache", args.model)
    if args.stage in {"index", "all"}: run_index(args.work.resolve(), args.out.resolve(), args.model, args.batch_size, args.device)


if __name__ == "__main__": main()
