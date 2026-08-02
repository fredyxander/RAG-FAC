# Guía de colaboración

## Flujo de cambios

1. Cree una rama corta desde la versión estable.
2. Mantenga el corpus fuera de Git y no modifique los archivos fuente.
3. Ejecute las pruebas antes de enviar cambios.
4. Si cambia extracción, limpieza, chunking o encoder, reconstruya índice, metadata, resultados e informe como una unidad.
5. Adjunte al cambio la salida de `src/validar_entrega.py` y el SHA-256 de los artefactos finales.

## Criterios de revisión

- No se aceptan modelos generativos en ingesta o recuperación.
- Los campos obligatorios de metadata no pueden renombrarse.
- El orden de `metadata.jsonl` debe seguir el orden interno de FAISS.
- Un cambio de texto exige nuevos embeddings.
- Las reglas específicas de consultas deben ser deterministas, legibles y estar justificadas en el informe.
- El informe debe renderizarse y revisarse página por página.

## Convenciones

- Python 3.11 y UTF-8.
- Funciones pequeñas, nombres descriptivos y comentarios solo cuando expliquen una decisión no evidente.
- Pruebas con `unittest`; los fixtures se crean en directorios temporales.
- No incluir credenciales, cachés, corpus ni binarios generados en commits.
