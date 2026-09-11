#!/usr/bin/env python3
"""
Genera un catálogo de muestra para poder probar la web sin scrapear.

Los títulos de partida son crudos a propósito (chino, códigos de proveedor,
rangos de talla, ruido comercial): así el dataset de demo se produce con el
MISMO pipeline de limpieza que usa el scraper real, y sirve de prueba visual
de la normalización.

Las imágenes son SVG generados localmente (gradiente con el acento de la
marca), de modo que el repositorio no incluye material de terceros y la web
funciona en local sin red.

    python3 scraper/make_sample_data.py
    -> web/data/catalog.sample.json  (+ copia en web/data/catalog.json)
    -> web/assets/photos/_demo/...
"""

from __future__ import annotations

import json
import os
import shutil
from typing import Dict, List

import config
from cleaning import normalize_product
from yupoo_scraper import build_catalog, write_json

DEMO_DIR = os.path.join(config.PHOTOS_DIR, "_demo")
DEMO_PUBLIC = f"{config.PHOTOS_PUBLIC_PREFIX}/_demo"

# (título crudo tal como aparecería en Yupoo, tienda de origen, nº de fotos)
RAW_ALBUMS = [
    ("耐克 Nike Air Max Plus Drift 黑白 36-45 货号DZ5485-612", "gyf5618-1688", 4),
    ("Nike Air Max Plus TN 全黑 36-45 top quality", "gyf5618-1688", 3),
    ("耐克 Nike Dunk Low 熊猫 36-45 半码", "gyf5618-1688", 5),
    ("Nike Dunk Low Grey Fog 36-45", "gyf5618-1688", 3),
    ("Nike Dunk Low 反转熊猫 36-44", "beilimaoyi", 3),
    ("Nike SB Dunk Low Paris 36-45 #8832", "beilimaoyi", 4),
    ("耐克 Nike Air Force 1 Low 白色 36-45 wholesale", "beilimaoyi", 4),
    ("Nike Air Max 90 Infrared 36-46", "beilimaoyi", 3),
    ("Nike Air Max 97 银色 36-45", "youfu1188", 3),
    ("Nike Zoom Vomero 5 Photon Dust 36-45", "youfu1188", 4),
    ("AJ1 Air Jordan 1 Low Travis Scott 36-46 #8832", "youfu1188", 5),
    ("Air Jordan 1 High Chicago 40-46 现货", "youfu1188", 4),
    ("Air Jordan 4 Military Black 40-46", "xingshidaimaoyi", 3),
    ("Air Jordan 11 Cool Grey 40-46 不含半码", "xingshidaimaoyi", 3),
    ("【现货】Adidas Samba OG Cloud White 36-44 半码", "xingshidaimaoyi", 5),
    ("阿迪达斯 Adidas Samba OG 黑白 36-44", "xingshidaimaoyi", 3),
    ("Adidas Gazelle Bold 粉白 36-40", "meilun009", 4),
    ("Adidas Campus 00s 咖啡色 36-45 IE3439", "meilun009", 3),
    ("YEEZY BOOST 350 V2 Zebra 36-48", "meilun009", 4),
    ("Yeezy Foam Runner 米白 36-45", "meilun009", 3),
    ("New Balance 9060 Sea Salt 36-45 top quality wholesale", "gyf5618-1688", 4),
    ("新百伦 New Balance 2002R 灰色 36-45", "gyf5618-1688", 3),
    ("New Balance 550 白绿 36-44 半码", "beilimaoyi", 3),
    ("亚瑟士 ASICS GEL-NIMBUS 9 白蓝 36-45", "youfu1188", 4),
    ("ASICS Gel-Kayano 14 银色 36-45", "youfu1188", 4),
    ("ASICS Gel-Lyte III 奶茶色 36-44", "xingshidaimaoyi", 3),
    ("萨洛蒙 Salomon XT-6 Black Phantom 36-45", "xingshidaimaoyi", 4),
    ("Salomon ACS Pro 薄荷绿 36-45", "meilun009", 3),
    ("Puma Palermo 军绿 36-44", "meilun009", 3),
    ("Vans Old Skool 黑白 35-44", "beilimaoyi", 3),
    ("匡威 Converse Chuck 70 米白 35-44", "beilimaoyi", 3),
    ("巴黎世家 Balenciaga Triple S 35-45 不含半码", "youfu1188", 4),
    ("Asics Gel-Quantum 360 湖水蓝 36-45", "gyf5618-1688", 3),
    ("Nike V2K Run 灰白 36-45 半码", "gyf5618-1688", 4),
]

# Nota de maquetación: las tarjetas recortan la foto a 4:3 con `object-fit:
# cover`, así que de un cuadrado solo se ve la franja central (y ≈ 113-788).
# Todo el contenido del placeholder vive dentro de esa zona segura.
SVG_TEMPLATE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 900" width="900" height="900">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#17171e"/>
      <stop offset="58%" stop-color="#0c0c11"/>
      <stop offset="100%" stop-color="{accent}1f"/>
    </linearGradient>
    <radialGradient id="glow" cx="50%" cy="55%" r="55%">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="{accent}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <rect width="900" height="900" fill="url(#bg)"/>
  <circle cx="450" cy="500" r="300" fill="url(#glow)"/>

  <g fill="none" stroke="{accent}" stroke-opacity="0.6" stroke-width="8"
     stroke-linecap="round" stroke-linejoin="round">
    <path d="M150 646 v-38 q0-30 30-40 l148-50 q26-9 44-28 l72-78 q16-17 39-13
             l33 6 q20 4 22 25 l5 48 q3 23 24 35 l150 86 q43 25 49 66 q3 18-16 18
             H168 q-18 0-18-17 z"/>
    <path d="M214 566 q10-42 52-62" stroke-width="6" stroke-opacity="0.45"/>
    <path d="M470 452 l92 70" stroke-width="6" stroke-opacity="0.45"/>
    <path d="M168 646 h614" stroke-width="5" stroke-opacity="0.35"/>
  </g>

  <text x="62" y="206" font-family="'Space Grotesk','Inter',system-ui,sans-serif" font-size="28"
        font-weight="700" fill="{accent}" letter-spacing="5">{brand}</text>
  <text x="62" y="262" font-family="'Inter',system-ui,sans-serif" font-size="40" font-weight="600"
        fill="#f2f2f5">{model}</text>
  <text x="62" y="306" font-family="'Inter',system-ui,sans-serif" font-size="26" fill="#9a9aa8">{colorway}</text>
  <text x="62" y="752" font-family="'Inter',system-ui,sans-serif" font-size="21" fill="#5c5c68"
        letter-spacing="3">DEMO · FOTO {index}/{total}</text>
</svg>
"""


def escape(text: str) -> str:
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def write_placeholder(path: str, product: Dict, index: int, total: int) -> None:
    svg = SVG_TEMPLATE.format(
        accent=product["accent"],
        brand=escape(product["brand"].upper()),
        model=escape(product["model"])[:34],
        colorway=escape(product["colorway"])[:38],
        index=index,
        total=total,
    )
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(svg)


def main() -> int:
    if os.path.isdir(DEMO_DIR):
        shutil.rmtree(DEMO_DIR)

    store_names = {store["id"]: store["name"] for store in config.STORES}
    products: List[Dict] = []

    for position, (raw_title, store_id, photo_count) in enumerate(RAW_ALBUMS, start=1):
        product = normalize_product(raw_title)
        album_id = f"{9000 + position}"

        images = []
        for index in range(1, photo_count + 1):
            rel = f"{store_id}/{album_id}/{index:03d}.svg"
            write_placeholder(os.path.join(DEMO_DIR, rel), product, index, photo_count)
            images.append(f"{DEMO_PUBLIC}/{rel}")

        product.update(
            {
                "id": f"{store_id}-{album_id}",
                "store": store_id,
                "store_name": store_names.get(store_id, store_id),
                "album_url": f"https://{store_id}.x.yupoo.com/albums/{album_id}",
                "cover": images[0],
                "images": images,
                "image_count": len(images),
            }
        )
        products.append(product)

    catalog = build_catalog(products, config.STORES)
    catalog["demo"] = True

    sample_path = os.path.join(config.DATA_DIR, "catalog.sample.json")
    write_json(sample_path, catalog)
    shutil.copyfile(sample_path, os.path.join(config.DATA_DIR, "catalog.json"))

    stats = catalog["stats"]
    print(f"Catálogo de muestra generado: {stats['products']} productos, "
          f"{stats['models']} modelos, {stats['brands']} marcas, {stats['images']} imágenes")
    print(f"  {sample_path}")
    print(f"  {os.path.join(config.DATA_DIR, 'catalog.json')} (copia activa)")
    print(json.dumps(catalog["brands"][:5], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
