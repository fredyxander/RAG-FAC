FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/cache/huggingface \
    SENTENCE_TRANSFORMERS_HOME=/cache/sentence-transformers

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements*.txt ./
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements-docker.txt

COPY src ./src
COPY tests ./tests
COPY pyproject.toml ./pyproject.toml
COPY entrega/generador.py ./entrega/generador.py
COPY README.md ./README.md

CMD ["python", "src/ejecutar_pipeline.py", "--corpus", "/data/corpus", "--device", "cpu"]
