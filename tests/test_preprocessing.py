from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fitz

from src.codefest_ingesta import (
    clean_text,
    detect_language,
    extract_csv,
    extract_html,
    extract_json,
    extract_pbf,
    extract_pdf,
    fragmentation_units,
)


class PreprocessingTests(unittest.TestCase):
    def test_clean_text_normalizes_controls_and_spacing(self):
        self.assertEqual(clean_text("  información\x00  útil\t \n\n\n final  "), "información útil\n\nfinal")

    def test_short_text_has_undefined_language(self):
        self.assertEqual(detect_language("dos palabras"), "und")

    def test_html_keeps_visible_structure_only(self):
        raw = "<nav>Menú</nav><h1>Título</h1><p>Texto &amp; contexto.</p><script>secreto()</script>"
        value = clean_text(extract_html(raw))
        self.assertIn("Título", value)
        self.assertIn("Texto & contexto.", value)
        self.assertNotIn("Menú", value)
        self.assertNotIn("secreto", value)

    def test_json_separates_descriptive_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "article.json"
            path.write_text(json.dumps({
                "title": "Título verificable", "url": "https://example.test/a", "authors": ["Ana"],
                "body_paragraphs": ["Primer párrafo.", "Segundo párrafo."]
            }), encoding="utf-8")
            text, metadata = extract_json(path)
        self.assertIn("Título verificable", text)
        self.assertIn("Primer párrafo.", text)
        self.assertNotIn("https://example.test/a", text)
        self.assertEqual(metadata["url"], "https://example.test/a")
        self.assertEqual(metadata["authors"], ["Ana"])

    def test_csv_rows_remain_independent_units(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "records.csv"
            with path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream); writer.writerow(["país", "valor"])
                writer.writerow(["Colombia", "10"]); writer.writerow(["Brasil", "20"])
            text, extra = extract_csv(path)
        doc = {"texto": text, **extra}
        self.assertEqual(fragmentation_units(doc), ["país: Colombia; valor: 10.", "país: Brasil; valor: 20."])

    def test_pbf_removes_exact_duplicate_features(self):
        duplicate = {"properties": {"name": "Bogotá"}, "geometry": {"type": "Point", "coordinates": [1, 2]}}
        decoded = {"municipios": {"features": [duplicate, duplicate]}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tile.pbf"; path.write_bytes(b"fixture")
            with patch("mapbox_vector_tile.decode", return_value=decoded):
                text, metadata = extract_pbf(path)
        self.assertEqual(text.count("Bogotá"), 1)
        self.assertEqual(metadata["features"], 1)
        self.assertEqual(metadata["duplicates_removed"], 1)

    def test_pdf_removes_repeated_margin_boilerplate(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.pdf"
            doc = fitz.open()
            for page_number in range(1, 5):
                page = doc.new_page()
                page.insert_text((72, 24), "INFORME CONFIDENCIAL")
                page.insert_text((72, 110), f"Contenido sustantivo de la página {page_number} para análisis.")
                page.insert_text((290, 820), str(page_number))
            doc.save(path); doc.close()
            text, metadata = extract_pdf(path)
        self.assertNotIn("INFORME CONFIDENCIAL", text)
        self.assertIn("Contenido sustantivo", text)
        self.assertGreaterEqual(metadata["boilerplate_blocks_removed"], 4)


if __name__ == "__main__":
    unittest.main()
