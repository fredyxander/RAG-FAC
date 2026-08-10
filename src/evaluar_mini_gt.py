#!/usr/bin/env python
"""Evalúa entrega/resultados.jsonl contra el mini ground truth manual (docs/mini_gt.json).

Métricas proxy (no son las oficiales, sirven para comparar iteraciones):
  - docs@3:  cuántos de los 3 documentos devueltos están anotados con grado >= 2.
  - frags@10: fracción del top-10 de fragmentos cuyo doc_id está anotado con grado >= 2.
Uso: python src/evaluar_mini_gt.py [ruta_resultados]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    resultados_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "entrega" / "resultados.jsonl"
    gt = json.loads((ROOT / "docs" / "mini_gt.json").read_text(encoding="utf-8"))
    gt = {k: v for k, v in gt.items() if k.startswith("q")}
    resultados = {}
    for line in resultados_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            resultados[row["query_id"]] = row

    total_docs = total_frac = 0.0
    print(f"{'consulta':9} {'docs@3':>7} {'frags@10':>9}  aciertos_top3")
    for qid, spec in sorted(gt.items()):
        relevant = {d for d, g in spec["expected"].items() if g >= 2}
        row = resultados.get(qid)
        if row is None:
            print(f"{qid:9} {'—':>7} {'—':>9}  (sin resultado)")
            continue
        top3 = [d["doc_id"] for d in row["documents"]]
        hits = [d for d in top3 if d in relevant]
        frag_share = sum(1 for f in row["fragments"] if f["doc_id"] in relevant) / max(1, len(row["fragments"]))
        total_docs += len(hits)
        total_frac += frag_share
        print(f"{qid:9} {len(hits)}/3    {frag_share:9.0%}  {', '.join(hits) or '—'}")
    n = len(gt)
    print(f"\nPromedios sobre {n} consultas anotadas: docs@3 = {total_docs / (3 * n):.0%}   frags@10 = {total_frac / n:.0%}")
    print("Nota: proxy direccional; el ground truth oficial puede diferir (ver notas en docs/mini_gt.json).")


if __name__ == "__main__":
    main()
