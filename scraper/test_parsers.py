#!/usr/bin/env python3
"""
Tests de los parsers y de la normalización, sin salir a la red.

Los fixtures reproducen la estructura HTML que sirve Yupoo (clases `album__*`,
atributos de lazy-load `data-src` / `data-origin-src`, paginador chino), de
forma que se puede validar el parseo antes de lanzar un scraping completo.

    python3 scraper/test_parsers.py      # o: python3 -m unittest discover scraper
"""

from __future__ import annotations

import unittest

import cleaning
import yupoo_scraper as scraper

STORE = {"id": "demo", "name": "Demo", "base": "https://demo.x.yupoo.com"}

ALBUM_LIST_HTML = """
<html><body>
<div class="showindex__children">
  <div class="album__main">
    <a class="album__main" href="/albums/111111?uid=1&isSubCat=false"
       title="耐克 Nike Dunk Low Panda 36-45">
      <img class="album__img" data-src="//photo.yupoo.com/demo/aaaa1111/small.jpg" alt="">
    </a>
    <div class="album__title">耐克 Nike Dunk Low Panda 36-45</div>
  </div>
  <div class="album__main">
    <a class="album__main" href="/albums/222222?uid=1">
      <img class="album__img" data-src="//photo.yupoo.com/demo/bbbb2222/small.jpg"
           alt="Adidas Samba OG Cloud White 36-44">
    </a>
  </div>
  <!-- enlace repetido al mismo álbum: no debe duplicar -->
  <a href="/albums/111111">otra vez</a>
</div>
<div class="pagination__jumpwrap">共 7 页</div>
<a href="/albums?tab=gallery&page=2">2</a>
<a href="/categories/4279607">Zapatillas</a>
<a href="/collections/4991159?page=1">Novedades</a>
</body></html>
"""

ALBUM_PAGE_HTML = """
<html><head><title>Nike Air Max Plus Drift 36-45</title></head><body>
<h1 class="showalbumheader__gallerytitle">耐克 Nike Air Max Plus Drift 黑白 36-45 货号DZ5485-612</h1>
<div class="showalbum__children">
  <img class="image__img" data-origin-src="//photo.yupoo.com/demo/cccc3333/origin.jpg"
       data-src="//photo.yupoo.com/demo/cccc3333/medium.jpg">
  <img class="image__img" data-src="//photo.yupoo.com/demo/dddd4444/medium.jpg">
  <!-- misma foto en otra resolución: debe contar una sola vez -->
  <img class="image__img" data-src="//photo.yupoo.com/demo/dddd4444/small.jpg">
</div>
<script>
  // foto inyectada por JS: solo la recoge el barrido por regex
  var extra = {"path": "//photo.yupoo.com/demo/eeee5555/big.jpg"};
</script>
</body></html>
"""


class TestAlbumListParsing(unittest.TestCase):
    def test_extrae_albumes_sin_duplicados(self):
        albums = scraper.parse_album_cards(ALBUM_LIST_HTML, STORE)
        ids = sorted(a["album_id"] for a in albums)
        self.assertEqual(ids, ["111111", "222222"])

    def test_titulo_desde_atributo_title_y_desde_alt(self):
        albums = {a["album_id"]: a for a in scraper.parse_album_cards(ALBUM_LIST_HTML, STORE)}
        self.assertIn("Dunk Low Panda", albums["111111"]["title"])
        self.assertIn("Samba OG", albums["222222"]["title"])

    def test_url_absoluta_y_sin_querystring(self):
        albums = {a["album_id"]: a for a in scraper.parse_album_cards(ALBUM_LIST_HTML, STORE)}
        self.assertEqual(albums["111111"]["url"], "https://demo.x.yupoo.com/albums/111111")

    def test_portada_normalizada_a_https(self):
        albums = {a["album_id"]: a for a in scraper.parse_album_cards(ALBUM_LIST_HTML, STORE)}
        self.assertTrue(albums["111111"]["cover"].startswith("https://photo.yupoo.com/"))

    def test_total_de_paginas_desde_el_paginador(self):
        self.assertEqual(scraper.detect_total_pages(ALBUM_LIST_HTML), 7)

    def test_descubre_categorias_y_colecciones(self):
        self.assertEqual(
            scraper.discover_categories(ALBUM_LIST_HTML),
            ["/categories/4279607", "/collections/4991159"],
        )


class TestAlbumPageParsing(unittest.TestCase):
    def test_titulo_del_album(self):
        title, _ = scraper.parse_album_photos(ALBUM_PAGE_HTML)
        self.assertIn("Air Max Plus Drift", title)

    def test_fotos_deduplicadas_por_resolucion(self):
        _, photos = scraper.parse_album_photos(ALBUM_PAGE_HTML)
        # cccc3333, dddd4444 y eeee5555 -> 3 fotos únicas, no 4
        self.assertEqual(len(photos), 3)

    def test_recoge_la_foto_inyectada_por_javascript(self):
        _, photos = scraper.parse_album_photos(ALBUM_PAGE_HTML)
        self.assertTrue(any("eeee5555" in p for p in photos))

    def test_prefiere_la_variante_origin(self):
        _, photos = scraper.parse_album_photos(ALBUM_PAGE_HTML)
        self.assertTrue(photos[0].endswith("/origin.jpg"))

    def test_variantes_de_resolucion_en_orden(self):
        variants = scraper.photo_variants("https://photo.yupoo.com/demo/x/medium.jpg")
        self.assertEqual(
            variants,
            [
                "https://photo.yupoo.com/demo/x/origin.jpg",
                "https://photo.yupoo.com/demo/x/big.jpg",
                "https://photo.yupoo.com/demo/x/medium.jpg",
                "https://photo.yupoo.com/demo/x/small.jpg",
            ],
        )


class TestImageHeaders(unittest.TestCase):
    def test_referer_de_la_tienda(self):
        headers = scraper.build_image_headers("https://demo.x.yupoo.com")
        self.assertEqual(headers["Referer"], "https://demo.x.yupoo.com/")
        self.assertEqual(headers["Origin"], "https://demo.x.yupoo.com")


class TestSizeNormalization(unittest.TestCase):
    def test_rango_simple(self):
        sizes, label = cleaning.extract_sizes("Nike Dunk Low 36-40")
        self.assertEqual(sizes, [36, 37, 38, 39, 40])
        self.assertEqual(label, "36-40")

    def test_medias_tallas_explicitas(self):
        sizes, _ = cleaning.extract_sizes("Adidas Samba 36-38 半码")
        self.assertEqual(sizes, [36, 36.5, 37, 37.5, 38])

    def test_media_talla_en_el_extremo(self):
        sizes, _ = cleaning.extract_sizes("Asics Gel 39-40.5")
        self.assertEqual(sizes, [39, 39.5, 40, 40.5])

    def test_negacion_de_medias_tallas(self):
        sizes, _ = cleaning.extract_sizes("Balenciaga Triple S 40-42 不含半码")
        self.assertEqual(sizes, [40, 41, 42])

    def test_enumeracion_de_tallas(self):
        sizes, _ = cleaning.extract_sizes("Vans Old Skool 36 37 38 39")
        self.assertEqual(sizes, [36, 37, 38, 39])

    def test_sin_tallas_no_inventa(self):
        sizes, label = cleaning.extract_sizes("Nike Air Force 1 blanco")
        self.assertEqual(sizes, [])
        self.assertIsNone(label)

    def test_no_confunde_codigo_con_talla(self):
        sizes, _ = cleaning.extract_sizes("Nike Dunk DZ5485-612")
        self.assertEqual(sizes, [])


class TestTitleNormalization(unittest.TestCase):
    def test_elimina_chino_codigos_y_ruido(self):
        product = cleaning.normalize_product(
            "耐克 Nike Air Max Plus Drift 黑白 36-45 货号DZ5485-612 wholesale top quality"
        )
        self.assertEqual(product["title"], "Nike Air Max Plus Drift Black White")
        self.assertEqual(product["sku"], "DZ5485-612")

    def test_jerarquia_marca_modelo_colorway(self):
        product = cleaning.normalize_product("AJ1 Air Jordan 1 Low Travis Scott 36-46 #8832")
        self.assertEqual(product["brand"], "Jordan")
        self.assertEqual(product["model"], "Air Jordan 1 Low")
        self.assertEqual(product["colorway"], "Travis Scott")

    def test_no_repite_la_marca_en_el_modelo(self):
        product = cleaning.normalize_product("New Balance 9060 Sea Salt 36-45")
        self.assertEqual(product["model"], "9060")
        self.assertEqual(product["title"], "New Balance 9060 Sea Salt")

    def test_capitalizacion_con_guion(self):
        product = cleaning.normalize_product("亚瑟士 ASICS GEL-NIMBUS 9 白蓝 36-45")
        self.assertEqual(product["model"], "Gel-Nimbus 9")
        self.assertEqual(product["colorway"], "White Blue")

    def test_mismo_modelo_agrupa_colorways(self):
        a = cleaning.normalize_product("Nike Dunk Low Panda 36-45")
        b = cleaning.normalize_product("Nike Dunk Low Grey Fog 36-45")
        self.assertEqual(a["model_id"], b["model_id"])
        self.assertNotEqual(a["colorway"], b["colorway"])

    def test_marca_desconocida_cae_en_fallback(self):
        product = cleaning.normalize_product("Zapatilla genérica 36-40")
        self.assertEqual(product["brand_id"], "otras")


class TestCatalogBuilder(unittest.TestCase):
    def test_estadisticas_y_agregados(self):
        products = [
            dict(cleaning.normalize_product("Nike Dunk Low Panda 36-40"), image_count=3),
            dict(cleaning.normalize_product("Nike Dunk Low Grey Fog 36-40"), image_count=2),
            dict(cleaning.normalize_product("Asics Gel-Nimbus 9 White Blue 41-42"), image_count=4),
        ]
        catalog = scraper.build_catalog(products, STORES := [STORE])
        self.assertEqual(catalog["stats"]["products"], 3)
        self.assertEqual(catalog["stats"]["models"], 2)
        self.assertEqual(catalog["stats"]["brands"], 2)
        self.assertEqual(catalog["stats"]["images"], 9)
        self.assertEqual(catalog["sizes"], [36, 37, 38, 39, 40, 41, 42])
        nike = next(b for b in catalog["brands"] if b["id"] == "nike")
        self.assertEqual(nike["count"], 2)
        self.assertEqual(nike["models"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
