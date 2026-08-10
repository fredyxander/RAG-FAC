# Validación manual de resultados — Día 2 (10 de agosto de 2026)

Revisión humana de las 50 consultas (`Extracto_Preguntas_50_v2.pdf`) contra `entrega/resultados.jsonl`,
cruzando cada `doc_id` con el nombre real del archivo según `Indice_Datos_Codefest.xlsx`.
Todas las consultas están en español: q001–q016 → Fenómeno 1, q017–q032 → Fenómeno 2, q033–q050 → Fenómeno 3.

## Veredicto global

| Fenómeno | Fuerte | Aceptable | Débil |
|---|---|---|---|
| F1 (IA militar) | q004, q009 | q002, q003, q005, q007, q011, q012, q013, q014, q016 | **q001, q006, q008, q010, q015** |
| F2 (espacio) | q021, q023, q026 | q017–q020, q022, q024, q028, q029, q030, q032 | **q025, q027, q031** |
| F3 (territorial) | q033, q040, q049 | q034–q037, q039, q041–q045, q047 | q038, q046, q048, q050 (media) |

F3 es el fenómeno más sólido (informes MAPP/OEA y Alertas de la Defensoría muy pertinentes). F2 es bueno
(fact sheets de RPO y reportes counterspace de SWF/CSIS bien recuperados). F1 es el más débil: varias
consultas operacionales (q006 doctrina, q008 targeting/enjambres, q010 anti-drones) devuelven texto de
gobernanza del ILIA en lugar de los observatorios de defensa (DAIO/CSET) donde está la evidencia.

## Problemas sistémicos detectados (por impacto)

1. **Textos duplicados dentro del mismo top-10 (28 casos detectados por escaneo automático).**
   El corpus incluye ediciones casi idénticas del mismo informe con `doc_id` distinto
   (`ILIA_2023.pdf` ≡ `ILIA_esp-compressed.pdf`, `ILIA_documento-ilia-2025.pdf` ≡ `ILIA_docuemnto-ilia-web.pdf`,
   ediciones anuales/idiomáticas de SWF y CSIS, atlas RESDAL). El generador deduplicaba solo por `chunk_id`,
   así que el mismo párrafo ocupaba 2–3 posiciones del ranking (p. ej. q005: solo 7 textos únicos en 10 posiciones).
   Un texto repetido no aporta ganancia adicional en NDCG@10: posición desperdiciada.

2. **Chunks de bibliografía, notas al pie, disclaimers, tablas de contenido y boilerplate web en posiciones altas
   (~20 casos).** Ejemplos: q001 rank 1 = bibliografía de DAIO-035; "Ni la Unión Europea ni ninguna persona…"
   (disclaimer legal del ILIA) 3 veces en q015–q016; "Explore Other Editions" (boilerplate web SWF) en q018;
   índice/TOC en q031 y q050; biografía de autora en q032. El `content_quality_factor` anterior era demasiado suave.

3. **El boost específico de q001 (×2.0 a chunks con términos CBRN) resultó contraproducente**: el rank 1 de q001
   terminó siendo una bibliografía (impulsada además por el boost de fuente), y el chunk CBRN genuinamente
   relevante quedó en rank 7. Retirado.

4. **Sesgo de idioma del componente TF-IDF**: consultas en español emparejan casi solo documentos en español;
   la evidencia en inglés (DAIO/CSET) queda subrepresentada en F1. Mitigado parcialmente por los `QUERY_HINTS`
   estáticos y el boost de fuente ×1.30 (que se conserva, ahora documentado en el código); la penalización de
   bibliografías más fuerte evita que ese boost promueva notas al pie.

5. **Texto corrupto por extracción** (sin espacios, en JSON de Alertas: q036 r10, q045 r3, q047 r6) y ediciones
   en ruso (q017 D2 = COPUOS briefing book ruso como documento 2). Penalizados por la nueva heurística de
   longitud media de palabra; el caso ruso queda además degradado por el factor de duplicados/calidad.

## Cambios aplicados a `entrega/generador.py` (requieren regenerar `resultados.jsonl`)

- **Dedup por texto normalizado** (`dedup_key`) en la selección del top-10 de fragmentos.
- **`content_quality_factor` reforzado**: penaliza densidad de URLs y de marcadores de cita
  ("last accessed", "[n]", doi, "retrieved from"), disclaimers legales, boilerplate editorial/web,
  tablas de contenido (puntos conductores) y texto sin espacios. Piso de 0.10.
- **Retirado el boost ad-hoc de q001 (CBRN ×2.0)**. Se conserva el boost de fuente DAIO_/CSET_ ×1.30
  con justificación en comentario (compensación del sesgo léxico de idioma).
- Imports pesados (`faiss`, `sentence_transformers`) movidos dentro de `main()` para que el módulo sea
  importable en tests sin instalar el stack completo.
- Nuevos tests en `tests/test_chunking_y_recuperacion.py` (12, todos en verde): completitud oracional del
  chunker (requisito obligatorio §3.3), tope de palabras, solape, factor de calidad, dedup y recorte ≤250.

## Mini ground truth manual (ítem pendiente del Día 0 — completado)

`docs/mini_gt.json` anota **12 consultas** (las 9 débiles + 3 anclas fuertes) con los documentos que
*deberían* aparecer, derivados del `Indice_Datos_Codefest.xlsx`, del catálogo oficial de DAIO
(título/país por estudio, extraído del Drive) y de contenido verificado — independiente de lo que
devuelve el sistema. `src/evaluar_mini_gt.py` puntúa cualquier `resultados.jsonl` contra ese archivo.

**Línea base del `resultados.jsonl` actual (pre-regeneración): docs@3 = 47 %, frags@10 = 35 %.**
Confirma el diagnóstico: q006 y q008 en 0/3 (devuelven gobernanza ILIA en lugar de DAIO/CSET),
q010/q015/q025/q031 en 1/3; las anclas q004 (3/3) y q021 (3/3) validan que la anotación es alcanzable.
Tras regenerar con los cambios del Día 2, correr de nuevo el script: el objetivo es subir docs@3 sin
degradar las anclas.

Hallazgo adicional del ejercicio: el **filtro duro por fenómeno** del generador excluye documentos
relevantes de otros fenómenos (q001 → SIPRI bio/nuclear está en F3; q015 → CEEEP chips en F3).
Si el ground truth oficial cruza fenómenos, ese filtro cuesta recall; queda anotado en `mini_gt.json`.

## Qué queda pendiente (Día 3)

1. **Regenerar `resultados.jsonl`** en la máquina que tiene `index.faiss`/`metadata.jsonl`
   (`docker compose run --rm pipeline` o `python entrega/generador.py`). Los cambios de arriba no surten
   efecto hasta regenerar. Revisar en el resultado nuevo, como mínimo, q001, q005, q008, q014 y q015.
2. Correr `src/validar_entrega.py` sobre el resultado regenerado.
3. Colocar `index.faiss` + `metadata.jsonl` en `entrega/base_vectorial/...` y publicarlos (LFS/Release).
4. Mencionar en el `informe_tecnico.pdf` la deduplicación de ediciones, el factor de calidad de contenido y
   el boost de fuente con su justificación (hoy el informe no los describe).

## Nota sobre documentos duplicados a nivel de top-3

No se deduplicó a nivel de documento: si el ground truth marca ambas ediciones como relevantes, devolver
las dos es correcto; si marca solo una, se pierde un slot. Sin acceso al ground truth es una apuesta 50/50
y se dejó el comportamiento actual. Caso típico: q005 devuelve `ILIA_2023.pdf` y `ILIA_esp-compressed.pdf`.
