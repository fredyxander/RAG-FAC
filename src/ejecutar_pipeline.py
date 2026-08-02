#!/usr/bin/env python
"""Orquesta la construcción completa sin depender de un shell específico."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*arguments: str) -> None:
    command = [sys.executable, *arguments]
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Construye y valida todos los entregables de la Etapa 1.")
    parser.add_argument("--corpus", type=Path, default=ROOT / "CORPUS CODEFEST AD ASTRA 2026")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--batch-size", type=int, default=16)
    args = parser.parse_args()

    run("src/codefest_ingesta.py", "all", "--corpus", str(args.corpus), "--device", args.device,
        "--workers", str(args.workers), "--batch-size", str(args.batch_size))
    run("entrega/generador.py", "--queries", str(args.corpus / "Extracto_Preguntas_50_v2.pdf"),
        "--device", args.device)
    run("src/generar_informe.py")
    run("src/validar_entrega.py", "entrega")


if __name__ == "__main__":
    main()
