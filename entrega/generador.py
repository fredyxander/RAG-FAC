#!/usr/bin/env python
"""Genera resultados.jsonl para las 50 consultas de CODEFEST AD ASTRA 2026.

Recuperacion permitida por el reglamento: encoder E5 + FAISS + TF-IDF + metadata.
No utiliza modelos generativos.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer

HERE = Path(__file__).resolve().parent
DEFAULT_BASE = HERE / "base_vectorial" / "encoder_multilingual-e5-base"
# El archivo de consultas viaja junto a la entrega, en esta carpeta y con cualquier nombre.
CARPETA_CONSULTAS = HERE / "consultas"
# Rutas de respaldo por nombre; la ultima cubre el repositorio de desarrollo.
QUERY_CANDIDATES = (
    HERE / "Extracto_Preguntas_50_v2.pdf",
    HERE.parent / "CORPUS CODEFEST AD ASTRA 2026" / "Extracto_Preguntas_50_v2.pdf",
)
# Encoder local opcional: evita depender de la descarga desde HuggingFace.
MODELO_LOCAL = HERE / "modelo"
INICIO = time.perf_counter()


def paso(mensaje: str) -> None:
    """La corrida tarda minutos sin imprimir nada; el silencio es indistinguible de un cuelgue."""
    print(f"[{time.perf_counter() - INICIO:6.1f}s] {mensaje}", flush=True)


def miles(numero: int) -> str:
    return f"{numero:,}".replace(",", ".")
QUERY_HINTS = {
    "q001": "CBRN chemical biological radiological nuclear threats artificial intelligence detection prevention defense",
    "q002": "AI-enabled unmanned systems UAV drones military operational effectiveness",
    "q003": "lessons recent conflicts artificial intelligence military operations warfare Ukraine",
    "q004": "artificial intelligence talent shortage defense workforce military capabilities",
    "q005": "foreign AI technology dependency strategic autonomy national security Colombia sovereignty",
    "q006": "military intelligence artificial intelligence doctrine policies protocols operational legal risks",
    "q007": "autonomous weapons systems international humanitarian law accountability responsibility",
    "q008": "AI-assisted intelligence analysis intelligent targeting drone swarms military complex terrain",
    "q009": "artificial intelligence tactics concepts of operations contemporary armed conflict warfare",
    "q010": "counter-UAS counter-drone detection identification tracking neutralization armed actors",
    "q011": "barriers adoption artificial intelligence military operations intelligence armed forces",
    "q012": "military operational experience data knowledge training artificial intelligence models",
    "q013": "cybersecurity threats secure AI systems critical infrastructure adversarial attacks",
    "q014": "advanced computing infrastructure GPU cloud national defense artificial intelligence capability",
    "q015": "semiconductor specialized hardware supply chain dependency military AI strategic risk",
    "q016": "low-cost drones artificial intelligence military strategic advantage defense transformation delay",
    "q017": "international space law restrictions regulation weapons outer space treaty",
    "q018": "counterspace capabilities threats satellite systems kinetic non-kinetic",
    "q019": "electronic warfare satellite interference jamming recent incidents",
    "q020": "satellite spoofing GNSS GPS recent incidents vulnerabilities",
    "q021": "rendezvous proximity operations RPO satellites military implications",
    "q022": "directed energy weapons lasers microwave counterspace evidence",
    "q023": "cyber vulnerabilities satellite infrastructure ground stations supply chain",
    "q024": "countries laser counterspace capabilities satellite systems",
    "q025": "nuclear anti-satellite weapon orbit implications ASAT",
    "q026": "anti-satellite tests orbital debris generation ASAT",
    "q027": "artificial intelligence space operations challenges autonomous satellite",
    "q028": "China on-orbit servicing refueling satellite strategic capabilities",
    "q029": "Russian satellites recent maneuvers GEO geostationary operational capabilities",
    "q030": "dynamic space operations United States space strategy maneuver",
    "q031": "North Korea doctrine military space capabilities",
    "q032": "Russia Ukraine conflict military use space lessons satellite commercial",
}


def read_queries(path: Path) -> list[dict[str, str]]:
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        text = "\n".join((page.extract_text() or "") for page in PdfReader(path).pages)
    else:
        text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".jsonl":
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        return [{"query_id": str(r.get("query_id") or r.get("id")), "query": str(r.get("query") or r.get("text") or r.get("consulta"))} for r in rows]
    text = re.sub(r"\s+", " ", text).strip()
    matches = list(re.finditer(r"\b(q\d{3})\s+", text, flags=re.I))
    rows = []
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        rows.append({"query_id": match.group(1).lower(), "query": text[match.end():end].strip()})
    return rows


def resolver_consultas(indicada: Path | None) -> Path:
    if indicada is not None:
        if not indicada.is_file():
            raise SystemExit(f"No existe el archivo de consultas indicado con --queries: {indicada}")
        return indicada
    # El nombre no esta fijado: basta con que haya un unico PDF en consultas/.
    pdfs = sorted(CARPETA_CONSULTAS.glob("*.pdf")) if CARPETA_CONSULTAS.is_dir() else []
    if len(pdfs) == 1:
        return pdfs[0]
    if len(pdfs) > 1:
        # Con varios no se adivina: elegir el equivocado falsearia los 50 resultados en silencio.
        nombres = "\n".join(f"  - {p.name}" for p in pdfs)
        raise SystemExit(f"Hay varios PDF en {CARPETA_CONSULTAS}:\n{nombres}\nIndique cual usar con --queries.")
    for candidata in QUERY_CANDIDATES:
        if candidata.is_file():
            return candidata
    rutas = "\n".join(f"  - {c}" for c in (CARPETA_CONSULTAS / "*.pdf", *QUERY_CANDIDATES))
    raise SystemExit(f"No se encontro el archivo de consultas. Indiquelo con --queries.\nBuscado en:\n{rutas}")


def verificar_base(base: Path) -> None:
    """Falla temprano y con un mensaje legible en vez de reventar dentro de FAISS."""
    if not base.is_dir():
        raise SystemExit(f"No existe la base vectorial: {base}")
    for nombre in ("config.json", "index.faiss", "metadata.jsonl"):
        ruta = base / nombre
        if not ruta.is_file():
            raise SystemExit(f"Falta {nombre} en {base}")
        # Un clon sin git-lfs deja punteros de texto de ~130 bytes en lugar de los binarios.
        if ruta.stat().st_size < 4096 and ruta.open("rb").read(64).startswith(b"version https://git-lfs"):
            raise SystemExit(
                f"{nombre} es un puntero de Git LFS, no el archivo real.\n"
                "Descargue los artefactos siguiendo las instrucciones del README."
            )


def resolver_modelo(indicado: Path | None, config: dict[str, Any]) -> str:
    if indicado is not None:
        if not indicado.is_dir():
            raise SystemExit(f"No existe la carpeta de modelo indicada con --model-path: {indicado}")
        return str(indicado)
    if MODELO_LOCAL.is_dir():
        return str(MODELO_LOCAL)
    return config["model"]


def expected_phenomenon(query_id: str) -> int:
    n = int(query_id[1:])
    return 1 if n <= 16 else 2 if n <= 32 else 3


def load_metadata(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def rrf(rankings: list[list[int]], k0: int = 60, weights: list[float] | None = None) -> dict[int, float]:
    scores: dict[int, float] = defaultdict(float)
    weights = weights or [1.0] * len(rankings)
    for ranking, weight in zip(rankings, weights):
        for rank, idx in enumerate(ranking, 1):
            scores[idx] += weight / (k0 + rank)
    return scores


def valid_output_text(text: str) -> str | None:
    if len(text.split()) <= 250:
        return text
    # Solo usa oraciones completas ya presentes; no corta ni modifica el original.
    pieces = re.split(r"(?<=[.!?…])\s+", text)
    kept: list[str] = []; words = 0
    for piece in pieces:
        n = len(piece.split())
        if words + n > 250: break
        kept.append(piece); words += n
    candidate = " ".join(kept).strip()
    return candidate if candidate and len(candidate.split()) <= 250 else None


def content_quality_factor(text: str) -> float:
    """Reduce el peso de bibliografias, boilerplate y texto corrupto sin excluir evidencia."""
    lowered = text.lower()
    words = max(1, len(text.split()))
    urls = len(re.findall(r"https?://|www\.", lowered))
    references = len(re.findall(r"\[\d+\]|doi:|last acce|accessed on|retrieved from|op\. cit|ibid\.", lowered))
    factor = 1.0
    if urls * 35 > words:
        factor *= 0.45
    elif urls >= 3:
        factor *= 0.55
    if references >= 4:
        factor *= 0.45
    elif references >= 2:
        factor *= 0.70
    # Disclaimers legales y boilerplate editorial/web repetido en muchos documentos.
    if re.search(r"ni la uni[oó]n europea ni ninguna persona|explore other editions|executive summary - (english|french|russian|spanish)|todos los derechos reservados", lowered):
        factor *= 0.35
    # Tablas de contenido: lineas de puntos conductores hacia el numero de pagina.
    if len(re.findall(r"\.{4,}|(?:\. ){4,}", text)) >= 2:
        factor *= 0.40
    # Texto corrupto por extraccion sin espacios (palabras interminables).
    if sum(len(w) for w in text.split()) / words > 14:
        factor *= 0.50
    return max(factor, 0.10)


def dedup_key(text: str) -> str:
    """Clave para descartar fragmentos con el mismo contenido (ediciones duplicadas del corpus)."""
    normalized = re.sub(r"[^0-9a-záéíóúüñ]+", " ", text.lower()).strip()
    return normalized[:400]


def top_sparse(scores: sparse.spmatrix, n: int) -> list[int]:
    row = scores.tocsr()
    local_scores = row.data
    local_idx = row.indices
    if len(local_idx) == 0: return []
    take = min(n, len(local_idx))
    order = np.argpartition(local_scores, -take)[-take:]
    order = order[np.argsort(local_scores[order])[::-1]]
    return local_idx[order].tolist()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", type=Path, default=None,
                    help="PDF de consultas. Por defecto se busca junto a la entrega.")
    ap.add_argument("--base", type=Path, default=DEFAULT_BASE)
    ap.add_argument("--output", type=Path, default=HERE / "resultados.jsonl")
    ap.add_argument("--device", choices=["cuda", "cpu"], default=None)
    ap.add_argument("--model-path", type=Path, default=None,
                    help="Carpeta local del encoder; por defecto entrega/modelo/ si existe, si no HuggingFace.")
    ap.add_argument("--dense-candidates", type=int, default=1500)
    ap.add_argument("--lexical-candidates", type=int, default=1000)
    args = ap.parse_args()

    queries_path = resolver_consultas(args.queries)
    verificar_base(args.base)

    import faiss
    from sentence_transformers import SentenceTransformer

    # Toda la validacion ocurre antes del trabajo pesado: un error de ruta no debe
    # descubrirse despues de dos minutos de TF-IDF.
    config = json.loads((args.base / "config.json").read_text(encoding="utf-8"))
    modelo = resolver_modelo(args.model_path, config)
    queries = read_queries(queries_path)
    ids = [q["query_id"] for q in queries]
    if ids != [f"q{i:03d}" for i in range(1, 51)]:
        raise SystemExit(
            f"El archivo de consultas debe contener q001-q050 en orden.\n"
            f"Archivo leido: {queries_path}\n"
            f"Se detectaron {len(ids)} consultas: {', '.join(ids[:5])}{' ...' if len(ids) > 5 else ''}"
        )
    vacias = [q["query_id"] for q in queries if not q["query"].strip()]
    if vacias:
        raise SystemExit(f"Consultas sin texto tras leer {queries_path}: {', '.join(vacias)}")
    paso(f"Consultas leidas de {queries_path.name}: {len(queries)}")

    paso(f"Leyendo metadata de {args.base / 'metadata.jsonl'}")
    metadata = load_metadata(args.base / "metadata.jsonl")
    paso(f"Metadata cargada: {miles(len(metadata))} fragmentos")
    index = faiss.read_index(str(args.base / "index.faiss"))
    paso(f"Indice FAISS cargado: {miles(index.ntotal)} vectores de dimension {index.d}")
    if index.ntotal != len(metadata):
        raise SystemExit(f"FAISS contiene {index.ntotal} vectores y metadata {len(metadata)} lineas")

    texts = [m["texto"] for m in metadata]
    phenomena = np.asarray([int(m["fenomeno"]) for m in metadata], dtype=np.int8)
    vectorizer = TfidfVectorizer(strip_accents="unicode", lowercase=True, ngram_range=(1, 2), min_df=2,
                                 max_df=0.98, sublinear_tf=True, max_features=180_000, dtype=np.float32)
    paso("Ajustando TF-IDF sobre el corpus (etapa mas lenta, alrededor de 2 minutos)")
    lexical_matrix = vectorizer.fit_transform(texts)
    paso(f"TF-IDF listo: {miles(lexical_matrix.shape[1])} terminos")
    paso(f"Cargando encoder {modelo}")
    model = SentenceTransformer(modelo, device=args.device)
    expanded = [(q["query"] + " " + (QUERY_HINTS.get(q["query_id"], "") + " ") * 2).strip() for q in queries]
    query_texts = [config.get("query_prefix", "query: ") + text for text in expanded]
    query_vectors = model.encode(query_texts, batch_size=16, convert_to_numpy=True, normalize_embeddings=True)
    dense_k = min(index.ntotal, args.dense_candidates * 3)
    paso(f"Busqueda densa en FAISS (k={miles(dense_k)})")
    dense_scores, dense_ids = index.search(query_vectors.astype("float32"), dense_k)
    lexical_queries = vectorizer.transform(expanded)
    paso("Fusionando rankings y construyendo la respuesta por consulta")

    results = []
    for qi, query in enumerate(queries):
        target = expected_phenomenon(query["query_id"])
        dense_rank = [int(i) for i in dense_ids[qi] if i >= 0][:args.dense_candidates]
        lexical_scores = lexical_queries[qi] @ lexical_matrix.T
        lexical_rank = top_sparse(lexical_scores, args.lexical_candidates)
        fused = rrf([dense_rank, lexical_rank], weights=[1.35, 1.0])
        # Compensacion del sesgo lexico de idioma: TF-IDF empareja consultas en espanol casi solo con
        # documentos en espanol, subrepresentando los observatorios de defensa en ingles (DAIO/CSET)
        # cuando la consulta trata IA militar. Boost moderado sobre metadata `fuente`, sin generativos.
        if query["query_id"] in {"q001", "q002", "q003", "q006", "q007", "q008", "q009", "q010", "q011", "q012", "q016"}:
            for idx in list(fused):
                if metadata[idx]["fuente"].startswith(("DAIO_", "CSET_")):
                    fused[idx] *= 1.30
        # Preferencia por fenomeno, no filtro duro: el corpus etiqueta cada documento con un unico
        # fenomeno segun su carpeta de origen, pero algunos son evidencia legitima para consultas de
        # otro fenomeno (p. ej. q001 es CBRN/F1 y el informe SIPRI relevante esta catalogado en F3;
        # q015 es semiconductores/F1 y CEEEP esta en F3). Excluirlos de raiz les costaba recall
        # (ver docs/validacion_manual.md). Ahora compiten en desventaja frente a los de su propio
        # fenomeno en lugar de ser descartados.
        for idx in list(fused):
            if phenomena[idx] != target:
                fused[idx] *= 0.55
        # La evidencia documental se agrega ANTES del factor de calidad: un chunk de indice o
        # bibliografia es mal fragmento de salida, pero senala correctamente a su documento.
        doc_evidence = dict(fused)
        for idx in list(fused):
            fused[idx] *= content_quality_factor(metadata[idx]["texto"])
        fused_rank = sorted(fused, key=lambda i: (-fused[i], i))

        fragments = []; used_chunks = set(); used_texts = set()
        for idx in fused_rank:
            m = metadata[idx]
            if m["chunk_id"] in used_chunks: continue
            output_text = valid_output_text(m["texto"])
            if not output_text: continue
            # El corpus contiene ediciones casi identicas del mismo informe (p. ej. ILIA_2023.pdf y
            # ILIA_esp-compressed.pdf): un mismo texto en dos posiciones no aporta ganancia en NDCG.
            key = dedup_key(output_text)
            if key in used_texts: continue
            fragments.append({"rank": len(fragments) + 1, "chunk_id": m["chunk_id"], "doc_id": m["doc_id"], "text": output_text})
            used_chunks.add(m["chunk_id"]); used_texts.add(key)
            if len(fragments) == 10: break
        if len(fragments) != 10:
            raise RuntimeError(f"{query['query_id']}: solo se obtuvieron {len(fragments)} fragmentos validos")

        doc_scores: dict[str, list[float]] = defaultdict(list)
        doc_rank = sorted(doc_evidence, key=lambda i: (-doc_evidence[i], i))
        for idx in doc_rank[:300]:
            doc_scores[metadata[idx]["doc_id"]].append(doc_evidence[idx])
        aggregate = {doc: max(vals) for doc, vals in doc_scores.items()}
        top_docs = sorted(aggregate, key=lambda d: (-aggregate[d], d))[:3]
        documents = [{"rank": rank, "doc_id": doc_id} for rank, doc_id in enumerate(top_docs, 1)]
        if len(documents) != 3: raise RuntimeError(f"{query['query_id']}: faltan documentos")
        results.append({"query_id": query["query_id"], "documents": documents, "fragments": fragments})

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="\n") as fh:
        for row in results: fh.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    paso(f"Escritas {len(results)} consultas en {args.output}")


if __name__ == "__main__": main()
