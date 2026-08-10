from __future__ import annotations

import unittest

from src.codefest_ingesta import make_chunks, sentences
from entrega.generador import content_quality_factor, dedup_key, valid_output_text


class ChunkerTests(unittest.TestCase):
    """Requisito obligatorio del reto: ningún fragmento puede contener oraciones incompletas."""

    def _texto(self, n: int, words_per_sentence: int = 12) -> str:
        return " ".join(
            f"La oración número {i} contiene información relevante " + "palabra " * (words_per_sentence - 7) + f"final{i}."
            for i in range(n)
        )

    def test_ninguna_oracion_cortada_entre_chunks(self):
        text = self._texto(120)
        originales = set(sentences(text))
        for chunk in make_chunks(text):
            for sent in sentences(chunk):
                self.assertIn(sent, originales, f"oración alterada o cortada: {sent!r}")

    def test_chunks_respetan_maximo_de_palabras(self):
        for chunk in make_chunks(self._texto(200), target_words=190, max_words=235):
            self.assertLessEqual(len(chunk.split()), 235)

    def test_solape_de_una_oracion_entre_chunks_consecutivos(self):
        chunks = make_chunks(self._texto(120), overlap_sentences=1)
        self.assertGreater(len(chunks), 1)
        for prev, cur in zip(chunks, chunks[1:]):
            self.assertEqual(sentences(prev)[-1], sentences(cur)[0])


class ContentQualityTests(unittest.TestCase):
    def test_texto_normal_no_se_penaliza(self):
        text = ("Los grupos armados ilegales consolidan control territorial mediante la imposición "
                "de normas de conducta a la población civil en zonas con baja presencia estatal. "
                "Este fenómeno se ha documentado en varios departamentos del país durante la última década.")
        self.assertEqual(content_quality_factor(text), 1.0)

    def test_bibliografia_se_penaliza_fuerte(self):
        text = ("Indice Latinoamericano de Inteligencia Artificial 2025, https://indicelatam.cl/documento.pdf "
                "(last accessed 18 February 2026). Ministry of Defense, https://www.gov.br/report.html "
                "(last acessed on 14 May 2024). CSET, https://cset.georgetown.edu/publication/ retrieved from archive. "
                "[373] Otro reporte técnico citado. [374] Departamento de Seguridad, doi:10.1000/x.")
        self.assertLess(content_quality_factor(text), 0.5)

    def test_disclaimer_legal_se_penaliza(self):
        text = ("Ni la Unión Europea ni ninguna persona que actúe en su nombre es responsable del uso "
                "que pueda hacerse de la información contenida en esta publicación.")
        self.assertLess(content_quality_factor(text), 0.5)

    def test_tabla_de_contenido_se_penaliza(self):
        text = ("12.2 - North Korean Direct-Ascent ASATs ................................ 12-02 "
                "12.3 - North Korean Electronic Warfare ................................ 12-05")
        self.assertLess(content_quality_factor(text), 0.5)

    def test_texto_sin_espacios_se_penaliza(self):
        text = ("EseinformeadvirtiosobreunadisputaentreestosdosgruposporelcontrolterritorialdelArchipielago "
                "yeldominioestrategicodelasrutasmaritimasdecomercializaciontransnacionaldedrogasyarmas "
                "laDefensoriasenaloquelatasadehomicidiosdelArchipielagocomenzoaescalar")
        self.assertLess(content_quality_factor(text), 0.6)


class DedupTests(unittest.TestCase):
    def test_misma_edicion_con_distinta_puntuacion_comparte_clave(self):
        a = "Los gobiernos de América Latina deben fomentar el desarrollo localizado de la IA."
        b = "Los gobiernos de América Latina  deben fomentar el desarrollo localizado de la IA"
        self.assertEqual(dedup_key(a), dedup_key(b))

    def test_textos_distintos_tienen_claves_distintas(self):
        self.assertNotEqual(dedup_key("La capacidad de cómputo regional es limitada."),
                            dedup_key("El talento humano es el motor del ecosistema."))


class ValidOutputTextTests(unittest.TestCase):
    def test_texto_corto_se_devuelve_intacto(self):
        self.assertEqual(valid_output_text("Una oración corta."), "Una oración corta.")

    def test_texto_largo_se_recorta_en_frontera_de_oracion(self):
        sentence = "Esta oración tiene exactamente ocho palabras para contar. "
        text = (sentence * 40).strip()  # 320 palabras
        result = valid_output_text(text)
        self.assertIsNotNone(result)
        self.assertLessEqual(len(result.split()), 250)
        self.assertTrue(result.endswith("contar."))
        self.assertEqual(len(result.split()) % 8, 0, "el recorte partió una oración")


if __name__ == "__main__":
    unittest.main()
