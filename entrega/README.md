# CODEFEST AD ASTRA 2026 — Etapa 1

Base de conocimiento vectorial y generador de resultados para las consultas `q001`–`q050`.

`generador.py` lee el índice FAISS, el almacén de metadata y el PDF de consultas, y escribe
`resultados.jsonl`. La recuperación combina un ranking denso (encoder `intfloat/multilingual-e5-base`
sobre `IndexFlatIP`) con TF-IDF mediante Reciprocal Rank Fusion. No interviene ningún modelo generativo.

> [!IMPORTANT]
> El índice y la metadata se versionan con **Git LFS**. Ejecute `git lfs install` **antes** de clonar,
> o el repositorio traerá archivos de texto de 130 bytes en lugar de los binarios y `generador.py` no
> podrá ejecutarse. Si ya clonó sin Git LFS, ejecute `git lfs pull`.

## Contenido del directorio

```text
base_vectorial/
  encoder_multilingual-e5-base/
    index.faiss            375.240 vectores de dimensión 768, escrito con faiss.write_index()
    metadata.jsonl         375.240 líneas, en el orden de los identificadores internos de FAISS
    config.json            modelo, dimensión y prefijos
resultados.jsonl           50 líneas, consultas q001–q050
informe_tecnico.pdf        decisiones de diseño, 7 páginas
generador.py               reproduce resultados.jsonl a partir del índice
```

Archivos añadidos para facilitar la reproducción:

```text
README.md
requirements.txt
consultas/Extracto_Preguntas_50_v2.pdf
```

## Requisitos

- **Git LFS.** Imprescindible para obtener el índice y la metadata.
- **Python ≥ 3.9.5.** Verificado en 3.11.9.
- **8 GB de RAM.** El pico medido es de 4,5 GB.
- **2,6 GB de disco** para los artefactos, más 1,1 GB del encoder.
- **Salida a internet** en la primera ejecución, para descargar el encoder desde HuggingFace.
  Con `--model-path` puede usarse una copia local y evitar la descarga.

No se requiere GPU: la ejecución en CPU tarda menos de cuatro minutos.

## 1. Clonar con Git LFS

`index.faiss` (1,1 GB) y `metadata.jsonl` (375 MB) superan lo que Git versiona directamente, por lo
que viajan con Git LFS.

```bash
git lfs install
git clone <URL del repositorio>
```

Si el repositorio ya estaba clonado sin Git LFS:

```bash
git lfs install
git lfs pull
```

Los identificadores de LFS son el SHA-256 del contenido, de modo que sirven para verificar la
descarga:

```bash
sha256sum base_vectorial/encoder_multilingual-e5-base/index.faiss
# cd73e7e4b365b8d89d640babd49a96912bb6c5719f5e2e6bd0d8e2aa981cceaf

sha256sum base_vectorial/encoder_multilingual-e5-base/metadata.jsonl
# d26cbac80c345285ab73507748c5eccfa5063137496915fd91a73f0f5b807a49
```

`generador.py` verifica que ambos existan y no hayan quedado como punteros antes de empezar.

## 2. Instalación

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

En Windows, `.venv\Scripts\python.exe`. Si ya dispone de un entorno con FAISS, Sentence Transformers
y PyTorch, `requirements.txt` es prescindible.

## 3. Ejecución

```bash
.venv/bin/python generador.py
```

Sin argumentos toma el PDF que se encuentre en `consultas/` y escribe `resultados.jsonl` en este
directorio. El nombre del archivo no importa: basta con que sea el único PDF de esa carpeta. Si hay
varios, el proceso se detiene y pide que se indique cuál.

Para usar un archivo de consultas ubicado en otro lugar, o para no sobrescribir el `resultados.jsonl`
entregado:

```bash
python generador.py --queries /ruta/consultas.pdf --output /ruta/salida.jsonl
```

`--queries` tiene prioridad sobre la búsqueda automática, así que no hace falta mover ni renombrar
nada.

Opciones: `--base` (carpeta del índice), `--device {cpu,cuda}`, `--model-path` (carpeta local del
encoder), `--dense-candidates`, `--lexical-candidates`. `HF_HOME` fija dónde se guarda el encoder
descargado.

El proceso imprime cada etapa con su marca de tiempo.

## 4. Verificación

El archivo generado debe coincidir con el entregado:

```bash
sha256sum resultados.jsonl
# 51df6af7c7b7a46b3bd741e22a9eedc74c8dccd26eae95daddcb15d824f9bb1f
```

## Referencia de ejecución

Windows 10, Python 3.11.9, CPU, sin GPU, 16 GB de RAM:

| Etapa | Tiempo |
|---|---:|
| Importar dependencias y leer consultas | 7 s |
| Carga de metadata | 5 s |
| Carga del índice FAISS | 3 s |
| Ajuste de TF-IDF | 96 s |
| Carga del encoder | 15 s |
| Búsqueda densa | 2 s |
| Fusión, selección y escritura | 59 s |
| **Total** | **186 s** |

El pico de memoria es de 4,5 GB, alcanzado durante el ajuste de TF-IDF. La primera ejecución es más
lenta si el índice y la metadata no están en la caché de disco del sistema: la carga de metadata
puede pasar de 5 a 30 segundos.

## Reproducibilidad

`resultados.jsonl` se reprodujo byte a byte en CPU y en GPU, y con `transformers` 5.14.1 y 5.15.0.
La salida no depende del hardware ni de esas versiones.

`generador.py` asume que el archivo de consultas contiene `q001`–`q050` en orden y que el fenómeno
de cada consulta se deriva de su identificador (`q001`–`q016` → 1, `q017`–`q032` → 2,
`q033`–`q050` → 3). Si no se cumple lo primero, el proceso se detiene con un mensaje explícito.

Si el entorno tiene instalada una rueda CUDA de PyTorch pero la máquina no tiene driver NVIDIA, el
proceso termina con una violación de acceso al construir la máscara de atención, y `--device cpu` no
evita ese fallo. Instalar la rueda de CPU lo resuelve:
`pip install torch --index-url https://download.pytorch.org/whl/cpu`.

## Licencias

| Componente | Licencia |
|---|---|
| `intfloat/multilingual-e5-base` | MIT |
| FAISS | MIT |
| sentence-transformers | Apache 2.0 |
| scikit-learn, SciPy, NumPy | BSD |
| PyTorch | BSD |
