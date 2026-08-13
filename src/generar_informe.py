#!/usr/bin/env python
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    HRFlowable,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "entrega" / "informe_tecnico.pdf"
ENCODER_DIR = ROOT / "entrega" / "base_vectorial" / "encoder_multilingual-e5-base"
NAVY = colors.HexColor("#102A43"); BLUE = colors.HexColor("#1677A6"); CYAN = colors.HexColor("#2EC4B6")
LIGHT = colors.HexColor("#EAF4F8"); GRAY = colors.HexColor("#52606D"); PALE = colors.HexColor("#F7FAFC")


def load_stats():
    summary = json.loads((ROOT / "work" / "cache" / "summary.json").read_text(encoding="utf-8"))
    config = json.loads((ENCODER_DIR / "config.json").read_text(encoding="utf-8"))
    by_f = Counter(); docs = set(); tokens = 0; chunks = 0
    with (ENCODER_DIR / "metadata.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            item = json.loads(line); chunks += 1; tokens += item["num_tokens"]
            by_f[int(item["fenomeno"])] += 1; docs.add(item["doc_id"])
    index = SimpleNamespace(ntotal=chunks, d=config["dimension"])
    return summary, config, chunks, index, by_f, len(docs), tokens / max(1, chunks)


class Report(BaseDocTemplate):
    def __init__(self, filename):
        super().__init__(filename, pagesize=A4, leftMargin=1.7*cm, rightMargin=1.7*cm, topMargin=1.7*cm, bottomMargin=1.5*cm,
                         title="Informe técnico - CODEFEST AD ASTRA 2026 Etapa 1", author="Equipo CODEFEST")
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="normal")
        self.addPageTemplates(PageTemplate(id="all", frames=frame, onPage=self.decorate))
    def decorate(self, canvas, doc):
        canvas.saveState(); w, h = A4
        canvas.setStrokeColor(colors.HexColor("#CBD5E1")); canvas.line(1.7*cm, 1.12*cm, w-1.7*cm, 1.12*cm)
        canvas.setFillColor(GRAY); canvas.setFont("Helvetica", 8)
        canvas.drawString(1.7*cm, 0.72*cm, "Base de conocimiento vectorial reproducible")
        canvas.drawRightString(w-1.7*cm, 0.72*cm, f"pág. {doc.page}")
        canvas.restoreState()


styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="CoverTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=27, leading=31,
                          textColor=NAVY, alignment=TA_LEFT, spaceAfter=14))
styles.add(ParagraphStyle(name="CoverSub", parent=styles["Normal"], fontSize=13, leading=18, textColor=BLUE, spaceAfter=18))
styles.add(ParagraphStyle(name="H1x", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=18, leading=22,
                          textColor=NAVY, spaceBefore=2, spaceAfter=10))
styles.add(ParagraphStyle(name="H2x", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=11.5, leading=14,
                          textColor=BLUE, spaceBefore=9, spaceAfter=5))
styles.add(ParagraphStyle(name="Bodyx", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.2, leading=13.2,
                          textColor=colors.HexColor("#243B53"), spaceAfter=6))
styles.add(ParagraphStyle(name="Smallx", parent=styles["BodyText"], fontSize=8, leading=10.5, textColor=GRAY))
styles.add(ParagraphStyle(name="KPI", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=19, leading=21,
                          textColor=NAVY, alignment=TA_CENTER))
styles.add(ParagraphStyle(name="KPILabel", parent=styles["Normal"], fontSize=7.5, leading=9, textColor=GRAY, alignment=TA_CENTER))


def p(text, style="Bodyx"): return Paragraph(text, styles[style])
def section(number, title): return [p(f"{number}. {title}", "H1x"), HRFlowable(width="100%", thickness=1.3, color=CYAN, spaceAfter=9)]
def bullets(items): return [p("• " + item, "Bodyx") for item in items]
def info_table(rows, widths=None):
    t = Table(rows, colWidths=widths, hAlign="LEFT", repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),NAVY),("TEXTCOLOR",(0,0),(-1,0),colors.white),
                           ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),("FONTSIZE",(0,0),(-1,-1),8),
                           ("LEADING",(0,0),(-1,-1),10),("GRID",(0,0),(-1,-1),0.35,colors.HexColor("#CBD5E1")),
                           ("VALIGN",(0,0),(-1,-1),"TOP"),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,PALE]),
                           ("LEFTPADDING",(0,0),(-1,-1),5),("RIGHTPADDING",(0,0),(-1,-1),5),
                           ("TOPPADDING",(0,0),(-1,-1),4),("BOTTOMPADDING",(0,0),(-1,-1),4)]))
    return t


def build():
    summary, cfg, chunk_count, index, by_f, docs, avg_tokens = load_stats()
    story = []
    story += [Spacer(1, 2.0*cm), p("INFORME TÉCNICO", "CoverSub"),
              p("Base de conocimiento<br/>vectorial", "CoverTitle"),
              p("CODEFEST • AD ASTRA 2026 — Etapa 1", "CoverSub"), Spacer(1, 0.4*cm),
              Table([[p(f"{docs:,}","KPI"), p(f"{chunk_count:,}","KPI"), p(str(cfg['dimension']),"KPI")],
                     [p("documentos indexados","KPILabel"),p("fragmentos","KPILabel"),p("dimensiones por vector","KPILabel")]],
                    colWidths=[5.2*cm]*3, style=[("BOX",(0,0),(-1,-1),0.6,CYAN),("INNERGRID",(0,0),(-1,-1),0.4,colors.HexColor("#CBD5E1")),
                                                     ("BACKGROUND",(0,0),(-1,-1),LIGHT),("TOPPADDING",(0,0),(-1,0),12),("BOTTOMPADDING",(0,1),(-1,1),12)]),
              Spacer(1, 0.7*cm), p("Propósito", "H2x"),
              p("Construir una infraestructura de recuperación exacta, multilingüe y trazable a partir del corpus oficial. El entregable incluye un índice FAISS serializado, metadata alineada uno a uno, resultados para q001–q050 y un generador reproducible sin modelos generativos."),
              Spacer(1, 1.2*cm), p("Versión 1.2  |  10 de agosto de 2026", "Smallx"), PageBreak()]

    story += section(1, "Arquitectura y decisiones")
    story += [p("La solución sigue una cadena determinista. Cada archivo listado en <i>Indice_Datos_Codefest.xlsx</i> conserva el DOC_ID oficial; la línea <i>i</i> de metadata corresponde exactamente al vector <i>i</i> del índice."),
              info_table([["Etapa","Entrada","Salida / control"],
                          ["Inventario","1.826 registros oficiales","Rutas, fenómeno y DOC_ID validados"],
                          ["Extracción",p("PDF, JSON, CSV, XLSX, TXT,<br/>imagen y PBF", "Smallx"),"Texto Unicode + trazabilidad + errores auditables"],
                          ["Chunking","Texto por documento","Oraciones completas, ventana y solapamiento"],
                          ["Codificación","prefijo passage: + chunk","Vector normalizado de 768 dimensiones"],
                          ["Persistencia","Matriz float32","IndexFlatIP + metadata.jsonl"],
                          ["Consulta","prefijo query: + consulta","Fusión RRF de ranking denso y TF-IDF"]], [3.1*cm,5.5*cm,7.0*cm]),
              p("Principios de diseño", "H2x")]
    story += bullets(["Completitud lingüística antes que tamaño fijo: los cortes se realizan en límites oracionales detectables.",
                      "Trazabilidad estable: DOC_ID del inventario, chunk_id ordinal y ruta relativa adicional.",
                      "Recuperación no generativa: solo vectores, puntuaciones léxicas y filtros de metadata.",
                      "Reanudación operativa: documentos y chunks quedan cacheados antes de codificar."])
    story += [p("Alcance", "H2x"), p("No se implementó grafo de conocimiento. Se priorizó una base obligatoria completa y reproducible; el grafo es un componente bonus y no afecta la validez del entregable."), PageBreak()]

    story += section(2, "Extracción y normalización")
    story += [p("El XLSX oficial se usa como manifiesto, por lo que archivos auxiliares (.DS_Store, preguntas e inventario) no entran al índice. La limpieza aplica Unicode NFC, remoción de controles y guiones blandos, unión de palabras partidas y compactación de espacios. El idioma predominante se detecta de forma determinista y acompaña cada fragmento."),
              info_table([["Formato","Tratamiento"],
                          ["PDF","Bloques ordenados; OCR local por página con menos de 8 palabras; remoción de márgenes repetidos."],
                          ["JSON","Cuerpo textual en orden; URL, fecha, autores, etiquetas e idioma se conservan como metadata."],
                          ["CSV / XLSX","Cada fila es una unidad independiente con pares encabezado–valor y celdas vacías omitidas."],
                          ["PBF","Capas y atributos a texto; deduplicación exacta por capa, propiedades y geometría."],
                          ["Imágenes","OCR local con umbral de confianza; sin texto verificable no se inventa contenido."],
                          ["TXT / HTML / MD","Texto visible y límites estructurales; se eliminan script, style, nav, footer y SVG."]], [3.3*cm,12.3*cm]),
              p("Controles de calidad", "H2x")]
    story += bullets([f"Inventario leído: {summary['archivos_encontrados']:,} archivos; documentos con contenido: {summary['documentos_extraidos']:,}.",
                      f"Errores o documentos vacíos registrados: {summary['errores']:,}; el detalle queda en la caché de auditoría.",
                      f"OCR local: {summary.get('paginas_ocr', 0):,} páginas y {summary.get('imagenes_con_ocr', 0):,} imágenes con texto verificable.",
                      f"Limpieza estructural: {summary.get('bloques_repetitivos_eliminados', 0):,} bloques repetidos y {summary.get('duplicados_pbf_eliminados', 0):,} elementos PBF duplicados removidos.",
                      "Cada fuente conserva SHA-256, tamaño y fecha de modificación para trazabilidad y reanudación segura."])
    story += [PageBreak()]

    story += section(3, "Estrategia de chunking")
    story += [p("Se emplea una estrategia híbrida estructural–oracional con ventana deslizante. Los bloques del documento preservan párrafos; luego se detectan finales de oración en español, inglés y portugués. El fragmento crece hasta un objetivo de 190 palabras y se cierra antes de superar 235 palabras, siempre en una frontera completa. Se repite una oración del fragmento anterior para conservar contexto."),
              info_table([["Parámetro","Valor","Justificación"],
                          ["Objetivo","190 palabras","Equilibra precisión temática y contexto."],
                          ["Máximo de construcción","235 palabras","Reserva margen frente al límite de salida de 250."],
                          ["Solapamiento","1 oración","Reduce pérdida de ideas en fronteras."],
                          ["Mínimo","5 palabras","Evita encabezados aislados sin información."],
                          ["Tokens","tokenizador E5","num_tokens refleja el encoder real, con tokens especiales."]], [5.0*cm,3.0*cm,7.6*cm]),
              p("Casos límite", "H2x"),
              p("Una oración extraordinariamente larga puede superar el objetivo sin ser cortada. En la salida, el generador toma únicamente una secuencia de oraciones completas que no exceda 250 palabras; si no existe una secuencia válida, descarta ese candidato y continúa en el ranking."),
              p("Resultado de fragmentación", "H2x"),
              Table([[p(f"{by_f[1]:,}","KPI"),p(f"{by_f[2]:,}","KPI"),p(f"{by_f[3]:,}","KPI"),p(f"{avg_tokens:.0f}","KPI")],
                     [p("Fenómeno 1","KPILabel"),p("Fenómeno 2","KPILabel"),p("Fenómeno 3","KPILabel"),p("tokens promedio","KPILabel")]],
                    colWidths=[3.9*cm]*4, style=[("BACKGROUND",(0,0),(-1,-1),LIGHT),("BOX",(0,0),(-1,-1),0.5,CYAN),
                                                 ("INNERGRID",(0,0),(-1,-1),0.3,colors.HexColor("#CBD5E1")),("TOPPADDING",(0,0),(-1,0),10),("BOTTOMPADDING",(0,1),(-1,1),10)]),
              PageBreak()]

    story += section(4, "Encoder e índice FAISS")
    story += [p("Encoder seleccionado: <b>intfloat/multilingual-e5-base</b>. Es un encoder público de la familia E5, con soporte multilingüe adecuado para español, inglés y portugués, salida de 768 dimensiones y longitud máxima de 512 tokens. Usa los prefijos recomendados <i>query:</i> y <i>passage:</i> para recuperación asimétrica."),
              info_table([["Criterio","Decisión"],
                          ["Multilingüe","Un único espacio vectorial para consultas y fuentes en tres idiomas."],
                          ["Calidad / costo","Modelo base: mejor capacidad que variantes pequeñas sin el costo de modelos de 1.024 dimensiones."],
                          ["Licencia","Modelo de acceso público con licencia MIT declarada en su ficha."],
                          ["Longitud","512 tokens; el chunking reduce truncamientos."],
                          ["Normalización","Todos los embeddings tienen norma L2 = 1."],
                          ["Índice","faiss.IndexFlatIP: búsqueda exacta por producto interno, equivalente a coseno."]], [4.0*cm,11.6*cm]),
              p("Persistencia y correspondencia", "H2x"),
              p(f"El índice contiene <b>{index.ntotal:,}</b> vectores de dimensión <b>{index.d}</b>. Se serializa con <i>faiss.write_index()</i> y se carga con <i>faiss.read_index()</i>. La metadata se escribe en el mismo orden de inserción; el validador exige que el número de líneas coincida con <i>index.ntotal</i> y verifica los ocho campos obligatorios."),
              p("Tipo exacto", "H2x"), p("IndexFlatIP evita parámetros de entrenamiento, nprobe o pérdida aproximada. Para el volumen observado, la exactitud y la simplicidad de reproducción justifican su costo lineal."), PageBreak()]

    story += section(5, "Recuperación y generación de resultados")
    story += [p("Cada consulta se codifica una sola vez. El ranking denso de FAISS se combina mediante Reciprocal Rank Fusion (k0 = 60) con un ranking TF-IDF de unigramas y bigramas. Esta capa léxica mejora nombres propios, acrónimos, países y códigos; RRF evita comparar escalas incompatibles. Una expansión técnica bilingüe y prioridades de fuente declaradas en el script aportan contexto determinista a las consultas breves."),
              info_table([["Paso","Operación"],
                          ["1","Lectura estricta de q001–q050 y detección del fenómeno según el bloque oficial de consultas."],
                          ["2","Búsqueda densa en FAISS sobre el índice completo, sin filtro previo."],
                          ["3","Búsqueda TF-IDF sobre el mismo corpus, también sin filtro previo."],
                          ["4","Fusión RRF y preferencia por fenómeno aplicada como factor multiplicativo, no como filtro."],
                          ["5","Agregación documental por la mejor evidencia, antes del factor de calidad."],
                          ["6","Factor de calidad y deduplicación por texto normalizado, solo para los fragmentos."],
                          ["7","Emisión de exactamente 3 documentos y 10 fragmentos por consulta."]], [2.0*cm,13.6*cm]),
              p("Post-filtros de calidad sobre texto y metadata", "H2x")]
    story += bullets(["<b>Factor de calidad de contenido:</b> penaliza determinísticamente fragmentos cuyo texto es bibliografía o notas al pie (densidad de URLs y marcadores de cita), disclaimers legales, tablas de contenido o texto corrupto de extracción. Opera solo sobre el campo texto y únicamente en la selección de fragmentos: la agregación documental usa la evidencia sin penalizar, porque un chunk de índice o bibliografía es mal fragmento de salida pero señala correctamente a su documento.",
                      "<b>Deduplicación por texto normalizado:</b> el corpus oficial contiene ediciones casi idénticas del mismo informe con DOC_ID distinto (p. ej. ILIA_2023.pdf y ILIA_esp-compressed.pdf); un mismo párrafo no ocupa dos posiciones del top-10.",
                      "<b>Prioridad de fuente (F1):</b> en consultas de IA militar se aplica un factor 1,30 a los observatorios de defensa DAIO/CSET vía metadata fuente. Compensa el sesgo del componente léxico, que empareja consultas en español casi exclusivamente con documentos en español y subrepresenta la evidencia en inglés.",
                      "<b>Preferencia por fenómeno:</b> los fragmentos cuyo campo fenomeno no coincide con el de la consulta reciben un factor 0,55. No se descartan: el corpus etiqueta cada documento con un único fenómeno según su carpeta, pero algunos son evidencia legítima para consultas de otro fenómeno, y excluirlos costaba recall."])
    story += [p("Cumplimiento de restricciones", "H2x")]
    story += bullets(["No se usan GPT, LLaMA ni ningún decoder en ingesta, reranking, filtrado o consulta.",
                      "La preferencia por fenómeno y los post-filtros operan exclusivamente sobre vectores, puntuaciones y metadata.",
                      "Cada texto de salida contiene como máximo 250 palabras y mantiene su chunk_id original.",
                      "El orden final es determinista ante el mismo corpus, dependencias y modelo."])
    story += [PageBreak()]

    story += section(6, "Reproducibilidad, validación y límites")
    story += [p("Reproducción", "H2x"),
              p("La ruta recomendada es <i>docker compose run --rm pipeline</i>: monta el corpus en solo lectura, conserva la caché del encoder y genera todos los artefactos. También puede usarse Python 3.11 y <i>src/ejecutar_pipeline.py</i>. El generador acepta --queries, --base, --output y --device."),
              p("Validaciones automáticas", "H2x")]
    story += bullets(["Carga nativa del índice y coincidencia ntotal == líneas de metadata.",
                      "Presencia y tipos lógicos de doc_id, chunk_id, fuente, formato, fenomeno, posicion, num_tokens y texto.",
                      "50 líneas en orden q001–q050; ranks consecutivos; 3 documentos y 10 fragmentos exactos.",
                      "Límite de 250 palabras por fragmento y reapertura del PDF técnico tras renderizado."])
    story += [p("Validación de calidad de recuperación", "H2x"),
              p("Se realizó una revisión humana de las 50 consultas contra el corpus (docs/validacion_manual.md) y se construyó un mini ground truth manual de 12 consultas anotadas de forma independiente contra el inventario oficial y el catálogo de fuentes (docs/mini_gt.json), con un evaluador automático (src/evaluar_mini_gt.py) que mide aciertos de documentos en el top-3 y procedencia de fragmentos en el top-10. Este ejercicio motivó la deduplicación por texto y el factor de calidad de contenido descritos en la Sección 5, y permite comparar iteraciones del sistema de forma direccional."),
              p("Limitaciones conocidas", "H2x"),
              p("El orden de lectura de PDF multicolumna y el OCR pueden introducir ruido. Algunos archivos del inventario pueden carecer de contenido legible; quedan registrados explícitamente y no generan vectores vacíos. TF-IDF se reconstruye al ejecutar el generador, lo que aumenta el tiempo inicial pero evita artefactos propietarios adicionales. El ground truth oficial no es público: el mini ground truth propio es una aproximación direccional, no una medición de NDCG/F1 reales. El corpus contiene ediciones duplicadas del mismo informe con DOC_ID distinto; a nivel de documento se conservan ambas por trazabilidad."),
              p("Referencias técnicas", "H2x"),
              p("Reto CODEFEST AD ASTRA 2026, Etapa 1; ficha pública de intfloat/multilingual-e5-base (Hugging Face); documentación oficial de FAISS y Sentence Transformers.", "Smallx")]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    Report(str(OUT)).build(story)
    print(OUT)


if __name__ == "__main__": build()
