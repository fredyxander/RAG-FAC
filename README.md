# CODEFEST AD ASTRA 2026 - Etapa 1

Pipeline reproducible para convertir el corpus oficial en una base de conocimiento vectorial y generar las respuestas `q001` a `q050` exigidas por el reto.

El repositorio contiene el código y las pruebas. El corpus y los artefactos generados se mantienen fuera de Git por tamaño y por trazabilidad de la fuente.

## Qué produce

```text
entrega/
  resultados.jsonl
  generador.py
  informe_tecnico.pdf
  base_vectorial/
    encoder_multilingual-e5-base/
      index.faiss
      metadata.jsonl
      config.json
```

El índice usa `intfloat/multilingual-e5-base`, embeddings normalizados e `IndexFlatIP`. La recuperación combina el ranking denso con TF-IDF mediante Reciprocal Rank Fusion, sin modelos generativos.

## Ejecución con Docker

Requisitos: Docker Desktop o Docker Engine con Compose y al menos 10 GB de memoria disponibles.

1. Copie el corpus oficial en `CORPUS CODEFEST AD ASTRA 2026/` o defina su ubicación en un archivo `.env`:

   ```text
   CORPUS_PATH=D:/datos/CORPUS CODEFEST AD ASTRA 2026
   ```

2. Construya la imagen:

   ```powershell
   docker compose build pipeline
   ```

3. Ejecute la construcción completa:

   ```powershell
   docker compose run --rm pipeline
   ```

4. Valide una entrega existente:

   ```powershell
   docker compose run --rm validate
   ```

La primera ejecución descarga el encoder público. El volumen `model-cache` conserva el modelo entre ejecuciones.

## Ejecución local

Se recomienda Python 3.11. En CPU:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-docker.txt
.venv\Scripts\python.exe src\ejecutar_pipeline.py --device cpu --workers 2 --batch-size 16
```

En una estación NVIDIA compatible con CUDA 13.0:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-cuda.txt
.venv\Scripts\python.exe src\ejecutar_pipeline.py --device cuda --workers 4 --batch-size 32
```

Las etapas también pueden ejecutarse por separado:

```powershell
.venv\Scripts\python.exe src\codefest_ingesta.py extract --workers 4
.venv\Scripts\python.exe src\codefest_ingesta.py rechunk-tokens
.venv\Scripts\python.exe src\codefest_ingesta.py index --device cuda --batch-size 32
.venv\Scripts\python.exe entrega\generador.py --device cuda
.venv\Scripts\python.exe src\generar_informe.py
.venv\Scripts\python.exe src\validar_entrega.py entrega
```

## Preprocesamiento

- PDF: bloques en orden de lectura, OCR local por página con bajo contenido y eliminación de cabeceras, pies y numeración repetidos.
- HTML: eliminación de elementos no visibles y conservación de límites estructurales.
- JSON: separación de cuerpo textual y metadata descriptiva.
- CSV/XLSX: filas independientes expresadas como pares `columna: valor`.
- Imágenes: OCR local con umbral de confianza; imágenes sin texto verificable no producen fragmentos artificiales.
- PBF: decodificación de capas y atributos, con deduplicación exacta de elementos.
- Texto: normalización Unicode NFC, limpieza de controles, espacios y palabras partidas.
- Idioma: detección determinista y persistencia en cada fragmento.

Los `DOC_ID` se leen del inventario oficial y permanecen estables en extracción, metadata, resultados y evaluación.

## Pruebas y controles

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe src\validar_entrega.py entrega
```

El validador comprueba:

- carga nativa de FAISS y alineación con el número de líneas de metadata;
- unicidad de `chunk_id`, posiciones consecutivas y campos obligatorios;
- límites de palabras y tokens;
- correspondencia exacta entre fragmentos recuperados y metadata;
- 50 consultas ordenadas, tres documentos y diez fragmentos por consulta;
- compilación de `generador.py` y máximo de ocho páginas del informe.

## Validación de calidad (mini ground truth)

`docs/validacion_manual.md` documenta la revisión humana de las 50 consultas. `docs/mini_gt.json` anota 12 consultas con los documentos esperados (independiente de lo que devuelve el sistema) y se evalúa con:

```powershell
.venv\Scripts\python.exe src\evaluar_mini_gt.py entrega\resultados.jsonl
```

Reporta docs@3 (aciertos en el top-3 de documentos) y frags@10 (procedencia del top-10 de fragmentos). Es un proxy direccional para comparar iteraciones, no las métricas oficiales.

## Artefactos publicados

`index.faiss` y `metadata.jsonl` exceden el límite de Git y se publican como GitHub Release (`base-vectorial-v*`). Para reconstituir la entrega sin reindexar:

```bash
gh release download base-vectorial-v1 -D entrega/base_vectorial/encoder_multilingual-e5-base/
```

## Archivos temporales y control de versiones

`work/cache/` contiene extracción normalizada, errores auditables y embeddings intermedios. Puede eliminarse y reconstruirse. El corpus, el índice, la metadata y los resultados están ignorados por Git; compártalos como artefactos de una versión o mediante almacenamiento institucional, no dentro del historial del repositorio.
