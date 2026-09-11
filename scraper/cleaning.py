"""
Normalización y limpieza de los datos crudos extraídos de Yupoo.

Responsabilidades:
  1. Detectar la marca (usando alias en inglés y chino, antes de eliminar CJK).
  2. Limpiar el título: fuera caracteres chinos, códigos de proveedor,
     rangos de tallas y ruido comercial.
  3. Expandir rangos de tallas ("36-40") a arrays numéricos ([36,37,38,39,40]),
     con soporte de medias tallas.
  4. Deducir el modelo base (Dunk Low, Gel-Nimbus 9, ...) y el colorway.

Todas las funciones son puras y testeables: `python3 scraper/cleaning.py`
ejecuta una batería de ejemplos reales para ver el resultado.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Tuple

from config import BRANDS, FALLBACK_BRAND, MODEL_PATTERNS

# --------------------------------------------------------------------------
# Expresiones regulares reutilizables
# --------------------------------------------------------------------------

# Rangos Unicode de ideogramas CJK + kana + puntuación asiática.
CJK_RE = re.compile(
    r"[⺀-⿿　-〿぀-ヿ㄀-ㄯ㐀-䶿"
    r"一-鿿豈-﫿︰-﹏＀-￯]+"
)

# "36-45", "36—46", "35~44", "36 a 45", "36至45", admite medias tallas.
SIZE_RANGE_RE = re.compile(
    r"(?<![\d.])(\d{2}(?:[.,]5)?)\s*(?:-|–|—|~|～|至|to|a)\s*(\d{2}(?:[.,]5)?)(?![\d.])",
    re.IGNORECASE,
)

# Enumeraciones tipo "36 37 38 39 40" o "36,37,38".
SIZE_LIST_RE = re.compile(r"(?:(?<=\s)|^)((?:\d{2}(?:[.,]5)?[\s,/]+){2,}\d{2}(?:[.,]5)?)(?=\s|$)")

# Códigos de artículo tipo Nike (DZ5485-612) o adidas (IE3439 / HQ4540).
# Se usan lookarounds en vez de \b porque el código suele venir pegado a un
# prefijo chino ("货号DZ5485-612"), donde \b no encuentra frontera.
SKU_RE = re.compile(r"(?<![A-Z0-9])([A-Z]{2}\d{4}-\d{3}|[A-Z]{2}\d{4}|[A-Z]{1,2}\d{5})(?![A-Z0-9-])")

# Códigos internos del proveedor: "#8832", "NO.1201", "X-2201", secuencias
# largas de dígitos sueltas, "P123", "货号" ya cae con el filtro CJK.
SUPPLIER_CODE_RE = re.compile(
    r"(?:#\s*\d+|\bno\.?\s*\d+\b|\b[a-z]{1,3}[-_]?\d{4,}\b|\b\d{5,}\b)",
    re.IGNORECASE,
)

# Ruido comercial habitual en los títulos de los álbumes.
NOISE_WORDS = [
    r"\bwholesale\b", r"\bretail\b", r"\bbatch\b", r"\bog\s*batch\b",
    r"\bpk\s*god\b", r"\blj\s*batch\b", r"\btop\s*version\b", r"\btop\s*quality\b",
    r"\bbest\s*quality\b", r"\bhigh\s*quality\b", r"\bfactory\b", r"\bfree\s*shipping\b",
    r"\bhot\s*sale\b", r"\bnew\s*arrival\b", r"\bin\s*stock\b", r"\bready\s*stock\b",
    r"\b1\s*:\s*1\b", r"\bs[- ]?grade\b", r"\bunisex\b", r"\bmen\s*women\b",
    r"\bmen'?s?\b", r"\bwomen'?s?\b", r"\bsize[s]?\b", r"\beur?\b(?=\s*\d)",
    r"\bprice\b", r"\bcheap\b", r"\bversion\b", r"\bwith\s*box\b",
]
NOISE_RE = re.compile("|".join(NOISE_WORDS), re.IGNORECASE)

# Restos de puntuación tras la limpieza.
PUNCT_EDGES_RE = re.compile(r"^[\s\-_/|·.,:;+*&()\[\]{}]+|[\s\-_/|·.,:;+*&()\[\]{}]+$")
MULTISPACE_RE = re.compile(r"\s{2,}")

# Palabras que deben mantener su capitalización especial.
CASING_OVERRIDES = {
    "og": "OG", "sb": "SB", "tn": "TN", "af1": "AF1", "nb": "NB",
    "xt": "XT", "acs": "ACS", "nmd": "NMD", "us": "US", "eu": "EU",
    "gt": "GT", "ii": "II", "iii": "III", "iv": "IV", "v": "V",
    "low": "Low", "mid": "Mid", "high": "High", "gs": "GS",
    "00s": "00s", "70s": "70s", "80s": "80s", "90s": "90s",
    "v2": "V2", "v1": "V1", "1970s": "1970s",
}

# Tallas mínimas / máximas aceptadas (evita confundir un código con una talla).
MIN_SIZE = 20.0
MAX_SIZE = 52.0

# Traducción de los colorways chinos más frecuentes. Se aplica ANTES de
# eliminar los caracteres CJK, así el colorway no se pierde en la limpieza.
# El orden importa: las claves más largas se sustituyen primero.
COLOR_TRANSLATIONS = {
    "反转熊猫": "Reverse Panda", "熊猫": "Panda",
    "奶茶色": "Milk Tea", "薄荷绿": "Mint Green", "湖水蓝": "Lake Blue",
    "香槟色": "Champagne", "军绿色": "Army Green", "军绿": "Army Green",
    "酒红色": "Wine Red", "酒红": "Wine Red", "藏青色": "Navy", "藏青": "Navy",
    "米白色": "Off White", "米白": "Off White", "米色": "Beige",
    "全黑": "All Black", "全白": "All White",
    "黑白": "Black White", "白黑": "White Black", "黑红": "Black Red",
    "红黑": "Red Black", "黑蓝": "Black Blue", "蓝黑": "Blue Black",
    "黑灰": "Black Grey", "灰黑": "Grey Black", "黑绿": "Black Green",
    "白蓝": "White Blue", "蓝白": "Blue White", "白灰": "White Grey",
    "灰白": "Grey White", "白红": "White Red", "红白": "Red White",
    "白绿": "White Green", "绿白": "Green White", "粉白": "Pink White",
    "黑色": "Black", "白色": "White", "红色": "Red", "蓝色": "Blue",
    "绿色": "Green", "黄色": "Yellow", "灰色": "Grey", "粉色": "Pink",
    "紫色": "Purple", "橙色": "Orange", "棕色": "Brown", "咖啡色": "Coffee",
    "银色": "Silver", "金色": "Gold", "米黄": "Cream",
}


# --------------------------------------------------------------------------
# Utilidades genéricas
# --------------------------------------------------------------------------

def slugify(value: str) -> str:
    """Convierte un texto en un identificador estable para URLs/IDs."""
    value = unicodedata.normalize("NFKD", value)
    value = value.encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return value or "sin-nombre"


def _normalize_width(text: str) -> str:
    """Pasa caracteres de ancho completo (１２３ＡＢ) a ASCII normal."""
    return unicodedata.normalize("NFKC", text)


# --------------------------------------------------------------------------
# 1. Marca
# --------------------------------------------------------------------------

def detect_brand(raw_title: str) -> Dict[str, str]:
    """
    Detecta la marca a partir del título CRUDO (aún con caracteres chinos).

    El orden de `BRANDS` importa: Jordan se evalúa antes que Nike para que
    "Air Jordan 1" no acabe clasificado como Nike.
    """
    haystack = " " + _normalize_width(raw_title).lower() + " "
    for brand in BRANDS:
        for alias in brand["aliases"]:
            if alias.lower() in haystack:
                return brand
    return FALLBACK_BRAND


# --------------------------------------------------------------------------
# 2. Tallas
# --------------------------------------------------------------------------

def _parse_size(token: str) -> Optional[float]:
    try:
        value = float(token.replace(",", "."))
    except ValueError:
        return None
    if MIN_SIZE <= value <= MAX_SIZE:
        return value
    return None


def _format_size(value: float) -> float:
    """Devuelve int cuando la talla es entera (JSON más limpio)."""
    return int(value) if float(value).is_integer() else round(value, 1)


def extract_sizes(raw_title: str) -> Tuple[List[float], Optional[str]]:
    """
    Extrae y expande las tallas presentes en el título.

    Soporta:
      - Rangos: "36-45" -> [36..45]
      - Rangos con media talla: "36-40.5" o "36-45 半码" -> paso 0.5
      - Enumeraciones: "36 37 38 39" -> [36,37,38,39]

    Devuelve `(tallas, etiqueta_original)`. Si no se detecta nada devuelve
    `([], None)` para que la ficha no mienta sobre disponibilidad.
    """
    text = _normalize_width(raw_title)
    lowered = text.lower()

    # ¿Se mencionan medias tallas explícitamente? Ojo a las negaciones.
    half_negated = ("不含半码" in text) or ("无半码" in text) or ("no half" in lowered)
    half_mentioned = (not half_negated) and (
        "半码" in text or "half size" in lowered or "含半" in text
    )

    match = SIZE_RANGE_RE.search(text)
    if match:
        low = _parse_size(match.group(1))
        high = _parse_size(match.group(2))
        if low is not None and high is not None and low < high:
            has_half_bound = (low % 1 == 0.5) or (high % 1 == 0.5)
            step = 0.5 if (half_mentioned or has_half_bound) else 1.0
            sizes: List[float] = []
            current = low
            while current <= high + 1e-9:
                sizes.append(_format_size(current))
                current += step
            return sizes, match.group(0).strip()

    match = SIZE_LIST_RE.search(text)
    if match:
        tokens = re.split(r"[\s,/]+", match.group(1))
        sizes = [_format_size(s) for s in (_parse_size(t) for t in tokens) if s is not None]
        sizes = sorted(set(sizes))
        if len(sizes) >= 2:
            return sizes, match.group(1).strip()

    return [], None


# --------------------------------------------------------------------------
# 3. Título limpio
# --------------------------------------------------------------------------

def extract_sku(raw_title: str) -> Optional[str]:
    """Recupera el código de artículo oficial (informativo, se guarda aparte)."""
    match = SKU_RE.search(_normalize_width(raw_title).upper())
    return match.group(1) if match else None


def _fix_casing_word(word: str) -> str:
    low = word.lower()
    if low in CASING_OVERRIDES:
        return CASING_OVERRIDES[low]
    if any(ch.isdigit() for ch in word):
        return word.upper()            # 2002r -> 2002R, v2 -> V2
    if word.isupper() and len(word) > 1:
        return word                    # siglas ya correctas (TN, OG, GEL)
    return word.capitalize()


def _fix_casing(text: str) -> str:
    """Capitaliza respetando siglas y guiones (gel-nimbus -> Gel-Nimbus)."""
    out = []
    for token in text.split(" "):
        if not token:
            continue
        if "-" in token and not token.startswith("-"):
            out.append("-".join(_fix_casing_word(part) if part else "" for part in token.split("-")))
        else:
            out.append(_fix_casing_word(token))
    return " ".join(out)


def translate_colors(text: str) -> str:
    """Sustituye los nombres de color chinos por su equivalente en inglés."""
    for cjk, translation in COLOR_TRANSLATIONS.items():
        if cjk in text:
            text = text.replace(cjk, f" {translation} ")
    return text


def clean_title(raw_title: str, brand_name: Optional[str] = None) -> str:
    """
    Limpia el título dejándolo legible en su idioma original (es/en).

    Orden de operaciones (importa):
      CJK -> rangos de talla -> SKU -> códigos de proveedor -> ruido comercial
      -> puntuación -> capitalización.
    """
    text = _normalize_width(raw_title or "")
    text = translate_colors(text)
    text = CJK_RE.sub(" ", text)
    text = SIZE_RANGE_RE.sub(" ", text)
    text = SIZE_LIST_RE.sub(" ", text)
    text = SKU_RE.sub(" ", text)
    text = SUPPLIER_CODE_RE.sub(" ", text)
    text = NOISE_RE.sub(" ", text)
    text = re.sub(r"[\"'“”‘’]+", " ", text)
    text = re.sub(r"[（）()\[\]{}【】]+", " ", text)
    text = re.sub(r"[·•|/\\]+", " ", text)
    text = MULTISPACE_RE.sub(" ", text).strip()
    text = PUNCT_EDGES_RE.sub("", text)
    text = MULTISPACE_RE.sub(" ", text).strip()

    if not text and brand_name:
        return brand_name
    return _fix_casing(text)


# --------------------------------------------------------------------------
# 4. Modelo base y colorway
# --------------------------------------------------------------------------

def detect_model(clean: str, brand: Dict[str, str]) -> str:
    """
    Deduce el modelo base a partir del título limpio.

    Prueba primero los patrones específicos de la marca, después los globales
    y, si nada casa, usa las 2-3 primeras palabras significativas.
    """
    text = clean.lower()
    patterns = MODEL_PATTERNS.get(brand["id"], []) + MODEL_PATTERNS.get("*", [])

    for pattern, template in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        groups = [g.strip() if g else "" for g in match.groups()]
        try:
            model = template.format(*groups)
        except IndexError:
            model = template
        model = MULTISPACE_RE.sub(" ", model).strip()
        return _fix_casing(model)

    # Fallback: quitar la marca del principio y quedarse con 3 palabras.
    stripped = re.sub(rf"^{re.escape(brand['name'])}\s*", "", clean, flags=re.IGNORECASE)
    words = [w for w in stripped.split(" ") if w]
    if not words:
        return brand["name"]
    return " ".join(words[:3])


def derive_colorway(clean: str, brand: Dict[str, str], model: str) -> str:
    """
    Lo que queda del título tras retirar modelo, marca y alias es el colorway.

    El orden es crítico: primero el modelo (que puede contener el nombre de la
    marca, como "Air Jordan 1 Low") y después la marca y sus alias cortos
    ("AJ1", "AF1", "TN"), que de otro modo quedarían huérfanos.
    """
    text = clean
    if model:
        text = re.sub(re.escape(model), " ", text, flags=re.IGNORECASE)
    text = re.sub(re.escape(brand["name"]), " ", text, flags=re.IGNORECASE)

    for alias in brand.get("aliases", []):
        alias = alias.strip()
        if len(alias) <= 4 and alias.isascii():
            text = re.sub(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", " ", text, flags=re.IGNORECASE)

    text = MULTISPACE_RE.sub(" ", text).strip()
    text = PUNCT_EDGES_RE.sub("", text).strip()

    # Elimina palabras repetidas consecutivas ("Low Low") conservando el orden.
    words, seen = [], set()
    for word in text.split(" "):
        key = word.lower()
        if key and key not in seen:
            seen.add(key)
            words.append(word)
    text = " ".join(words)

    return _fix_casing(text) if text else "Original"


# --------------------------------------------------------------------------
# API principal
# --------------------------------------------------------------------------

def normalize_product(raw_title: str) -> Dict[str, object]:
    """
    Convierte un título crudo de álbum en la estructura normalizada que
    consume la web: marca > modelo > colorway + tallas.
    """
    brand = detect_brand(raw_title)
    clean = clean_title(raw_title, brand["name"])
    sizes, size_label = extract_sizes(raw_title)
    model = detect_model(clean, brand)
    colorway = derive_colorway(clean, brand, model)

    # Título de exposición: "Marca Modelo Colorway" evitando repetir la marca
    # cuando ya forma parte del modelo ("Jordan" + "Air Jordan 1 Low").
    display_parts = []
    if brand["name"].lower() not in model.lower():
        display_parts.append(brand["name"])
    display_parts.append(model)
    if colorway and colorway.lower() != "original":
        display_parts.append(colorway)
    display = MULTISPACE_RE.sub(" ", " ".join(display_parts)).strip()

    return {
        "brand": brand["name"],
        "brand_id": brand["id"],
        "accent": brand["accent"],
        "model": model,
        "model_id": f"{brand['id']}__{slugify(model)}",
        "colorway": colorway,
        "title": display,
        "clean_title": clean,
        "raw_title": raw_title,
        "sizes": sizes,
        "size_label": size_label,
        "sku": extract_sku(raw_title),
    }


# --------------------------------------------------------------------------
# Auto-test manual: python3 scraper/cleaning.py
# --------------------------------------------------------------------------

if __name__ == "__main__":  # pragma: no cover
    SAMPLES = [
        "耐克 Nike Air Max Plus Drift 黑白 36-45 货号DZ5485-612",
        "亚瑟士 ASICS GEL-NIMBUS 9 白蓝 36-45",
        "【现货】Adidas Samba OG Cloud White 36-44 半码",
        "AJ1 Air Jordan 1 Low Travis Scott 36-46 #8832",
        "New Balance 9060 Sea Salt 36-45 top quality wholesale",
        "Salomon XT-6 Black Phantom 36-45",
        "Nike Dunk Low Panda 36 37 38 39 40",
        "巴黎世家 Balenciaga Triple S 35-45 不含半码",
        "YEEZY BOOST 350 V2 Zebra 36-48",
    ]
    for sample in SAMPLES:
        result = normalize_product(sample)
        print(f"\nIN : {sample}")
        print(f"OUT: [{result['brand']}] {result['model']} / {result['colorway']}")
        print(f"     title={result['title']!r} sku={result['sku']}")
        print(f"     sizes({len(result['sizes'])})={result['sizes']}")
