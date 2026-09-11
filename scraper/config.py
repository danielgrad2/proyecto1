"""
Configuración central del scraper de catálogos Yupoo.

Aquí se declaran:
  - Las tiendas (álbumes / colecciones / categorías) a procesar.
  - Las cabeceras HTTP necesarias para saltar el bloqueo de hotlink de Yupoo.
  - El diccionario de marcas (alias en inglés y chino) y sus acentos de color.
  - Los patrones de modelo base usados para agrupar colorways.

Modificar este fichero es suficiente para añadir nuevas tiendas o marcas:
el resto del pipeline es genérico.
"""

from __future__ import annotations

import os

# --------------------------------------------------------------------------
# Rutas
# --------------------------------------------------------------------------

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(BASE_DIR, "web")
DATA_DIR = os.path.join(WEB_DIR, "data")
PHOTOS_DIR = os.path.join(WEB_DIR, "assets", "photos")
CACHE_DIR = os.path.join(BASE_DIR, ".scraper-cache")

# Ruta (relativa a web/) que se escribe dentro del JSON para cada imagen.
PHOTOS_PUBLIC_PREFIX = "assets/photos"


# --------------------------------------------------------------------------
# Tiendas a procesar
# --------------------------------------------------------------------------
# `sections` admite tres formas:
#   - "albums"                -> pagina el listado completo /albums
#   - "/collections/<id>"     -> pagina una colección concreta
#   - "/categories/<id>"      -> pagina una categoría concreta
#
# Cuando `discover_categories` es True el scraper además detecta y recorre
# todas las categorías enlazadas en la navegación de la tienda, de modo que
# no se pierda ningún álbum que no aparezca en el listado principal.

STORES = [
    {
        "id": "gyf5618-1688",
        "name": "GYF5618",
        "base": "https://gyf5618-1688.x.yupoo.com",
        "sections": ["albums"],
        "discover_categories": True,
    },
    {
        "id": "beilimaoyi",
        "name": "Beili Maoyi",
        "base": "https://beilimaoyi.x.yupoo.com",
        "sections": ["albums"],
        "discover_categories": True,
    },
    {
        "id": "youfu1188",
        "name": "Youfu 1188",
        "base": "https://youfu1188.x.yupoo.com",
        # El enlace facilitado apunta a una colección concreta; se recorre esa
        # colección y, además, el listado global para no dejar nada fuera.
        "sections": ["/collections/4991159", "albums"],
        "discover_categories": True,
    },
    {
        "id": "xingshidaimaoyi",
        "name": "Xingshidai Maoyi",
        "base": "https://xingshidaimaoyi.x.yupoo.com",
        "sections": ["albums"],
        "discover_categories": True,
    },
    {
        "id": "yangnuo",
        "name": "Yangnuo",
        "base": "https://yangnuo.x.yupoo.com",
        "sections": ["/categories/4279607", "albums"],
        "discover_categories": True,
    },
    {
        "id": "meilun009",
        "name": "Meilun 009",
        "base": "https://meilun009.x.yupoo.com",
        "sections": ["albums"],
        "discover_categories": True,
    },
]


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)

BASE_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8,zh-CN;q=0.7",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
}

# Yupoo sirve las fotos desde photo.yupoo.com y responde 403 si el Referer no
# pertenece al dominio yupoo. Estas cabeceras son las que desbloquean la
# descarga: el Referer concreto de cada tienda se inyecta en tiempo de
# ejecución (ver scraper.build_image_headers).
IMAGE_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Sec-Fetch-Dest": "image",
    "Sec-Fetch-Mode": "no-cors",
    "Sec-Fetch-Site": "cross-site",
}

# Tamaños que ofrece el CDN, de mayor a menor calidad. Se intentan en orden:
# si `origin` devuelve 404 se cae a `big`, y así sucesivamente.
PHOTO_SIZES = ["origin", "big", "medium", "small"]

REQUEST_TIMEOUT = 25          # segundos
REQUEST_RETRIES = 4           # reintentos ante 5xx / errores de red
REQUEST_BACKOFF = 1.5         # factor de backoff exponencial
DEFAULT_DELAY = 0.6           # pausa entre peticiones HTML (segundos)
DEFAULT_IMAGE_WORKERS = 6     # descargas de imágenes en paralelo
MAX_PAGES_PER_SECTION = 400   # tope de seguridad anti-bucle
MAX_IMAGES_PER_ALBUM = 12     # fotos guardadas por álbum (0 = sin límite)


# --------------------------------------------------------------------------
# Marcas
# --------------------------------------------------------------------------
# `aliases` incluye variantes en inglés y en chino: la detección de marca se
# ejecuta ANTES de eliminar los caracteres CJK del título, de modo que un
# título como "耐克 Air Max 90 36-45" siga reconociéndose como Nike.

BRANDS = [
    {
        "id": "jordan",
        "name": "Jordan",
        "accent": "#E5373F",
        "aliases": ["air jordan", "jordan", "aj1", "aj4", "aj11", "乔丹", "aj"],
    },
    {
        "id": "nike",
        "name": "Nike",
        "accent": "#F45B26",
        "aliases": ["nike", "耐克", "dunk", "air force", "air max", "sb dunk", "blazer", "vomero", "pegasus"],
    },
    {
        "id": "yeezy",
        "name": "Yeezy",
        "accent": "#C9B79C",
        "aliases": ["yeezy", "椰子", "boost 350", "boost 700"],
    },
    {
        "id": "adidas",
        "name": "Adidas",
        "accent": "#6FD8F5",
        "aliases": ["adidas", "阿迪达斯", "阿迪", "samba", "gazelle", "campus", "superstar", "forum", "spezial", "ultraboost"],
    },
    {
        "id": "new-balance",
        "name": "New Balance",
        "accent": "#D8434E",
        "aliases": ["new balance", "newbalance", "nb ", "新百伦", "9060", "2002r", "1906r", "550"],
    },
    {
        "id": "asics",
        "name": "Asics",
        "accent": "#3B82F6",
        "aliases": ["asics", "亚瑟士", "gel-", "gel ", "kayano", "nimbus", "onitsuka", "鬼塚虎"],
    },
    {
        "id": "salomon",
        "name": "Salomon",
        "accent": "#B6F53D",
        "aliases": ["salomon", "萨洛蒙", "xt-6", "xt6", "acs pro", "speedcross"],
    },
    {
        "id": "puma",
        "name": "Puma",
        "accent": "#E9C46A",
        "aliases": ["puma", "彪马", "palermo", "speedcat", "suede"],
    },
    {
        "id": "vans",
        "name": "Vans",
        "accent": "#E2231A",
        "aliases": ["vans", "万斯", "old skool", "sk8-hi", "authentic"],
    },
    {
        "id": "converse",
        "name": "Converse",
        "accent": "#E6E6EA",
        "aliases": ["converse", "匡威", "chuck taylor", "all star", "1970s"],
    },
    {
        "id": "reebok",
        "name": "Reebok",
        "accent": "#4D8BF5",
        "aliases": ["reebok", "锐步", "club c", "question mid"],
    },
    {
        "id": "balenciaga",
        "name": "Balenciaga",
        "accent": "#C2C2CC",
        "aliases": ["balenciaga", "巴黎世家", "triple s", "track "],
    },
    {
        "id": "under-armour",
        "name": "Under Armour",
        "accent": "#B0B7C3",
        "aliases": ["under armour", "安德玛", "curry "],
    },
    {
        "id": "mizuno",
        "name": "Mizuno",
        "accent": "#4FD1A5",
        "aliases": ["mizuno", "美津浓", "wave rider", "wave prophecy"],
    },
    {
        "id": "saucony",
        "name": "Saucony",
        "accent": "#F2A65A",
        "aliases": ["saucony", "索康尼", "shadow 6000", "progrid"],
    },
    {
        "id": "hoka",
        "name": "Hoka",
        "accent": "#7BE0C4",
        "aliases": ["hoka", "clifton", "bondi", "speedgoat"],
    },
    {
        "id": "timberland",
        "name": "Timberland",
        "accent": "#D9A441",
        "aliases": ["timberland", "添柏岚", "大黄靴"],
    },
    {
        "id": "ugg",
        "name": "UGG",
        "accent": "#C8A587",
        "aliases": ["ugg", "雪地靴"],
    },
    {
        "id": "crocs",
        "name": "Crocs",
        "accent": "#8ED081",
        "aliases": ["crocs", "洞洞鞋"],
    },
    {
        "id": "li-ning",
        "name": "Li-Ning",
        "accent": "#EF476F",
        "aliases": ["li-ning", "li ning", "lining", "李宁", "韦德之道"],
    },
    {
        "id": "fila",
        "name": "Fila",
        "accent": "#6C8AE4",
        "aliases": ["fila", "斐乐", "disruptor"],
    },
]

# Marca de descarte cuando ninguna regla acierta.
FALLBACK_BRAND = {"id": "otras", "name": "Otras marcas", "accent": "#8B5CF6"}


# --------------------------------------------------------------------------
# Modelos base (para agrupar colorways bajo una misma ficha)
# --------------------------------------------------------------------------
# Se evalúan en orden: el primer patrón que casa define el modelo base.
# La clave es el brand_id; "*" se aplica a cualquier marca.

MODEL_PATTERNS = {
    "nike": [
        (r"\bair\s*max\s*plus\s*drift\b", "Air Max Plus Drift"),
        (r"\bair\s*max\s*plus\b|\btn\b", "Air Max Plus"),
        (r"\bair\s*max\s*(\d{2,4})\b", "Air Max {0}"),
        (r"\bair\s*max\s*(dn|scorpion|koko|terrascape)\b", "Air Max {0}"),
        (r"\bsb\s*dunk\s*(low|high|mid)\b", "SB Dunk {0}"),
        (r"\bdunk\s*(low|high|mid)\b", "Dunk {0}"),
        (r"\bair\s*force\s*1\s*(low|high|mid)\b", "Air Force 1 {0}"),
        (r"\bair\s*force\s*1\b|\baf1\b", "Air Force 1"),
        (r"\bblazer\s*(low|mid|high)\b", "Blazer {0}"),
        (r"\b(zoom\s*)?vomero\s*(\d+)\b", "Zoom Vomero {1}"),
        (r"\bpegasus\s*(\d+)\b", "Air Zoom Pegasus {0}"),
        (r"\bcortez\b", "Cortez"),
        (r"\bp[- ]?6000\b", "P-6000"),
        (r"\bv2k\b", "V2K Run"),
        (r"\bair\s*rift\b", "Air Rift"),
    ],
    "jordan": [
        (r"\b(air\s*)?jordan\s*1\s*(low|mid|high)\b", "Air Jordan 1 {1}"),
        (r"\b(air\s*)?jordan\s*(\d{1,2})\b", "Air Jordan {1}"),
        (r"\baj\s*(\d{1,2})\b", "Air Jordan {0}"),
        (r"\bjumpman\b", "Jumpman"),
    ],
    "adidas": [
        (r"\bsamba\s*(og|xlg)?\b", "Samba {0}"),
        (r"\bgazelle\s*(bold|indoor)?\b", "Gazelle {0}"),
        (r"\bcampus\s*(00s|80s)?\b", "Campus {0}"),
        (r"\bsuperstar\b", "Superstar"),
        (r"\bforum\s*(low|mid|high)?\b", "Forum {0}"),
        (r"\bhandball\s*spezial\b", "Handball Spezial"),
        (r"\bultra\s*boost\s*(\d+(?:\.\d+)?)?\b", "Ultraboost {0}"),
        (r"\bnmd\s*(r1|r2|s1)?\b", "NMD {0}"),
        (r"\badizero\b", "Adizero"),
    ],
    # Nota: las plantillas NO repiten el nombre de la marca (se muestra aparte).
    "yeezy": [
        (r"\b350\s*v2\b", "Boost 350 V2"),
        (r"\bfoam\s*runner\b", "Foam Runner"),
        (r"\bslide\b", "Slide"),
        (r"\b(?:boost\s*)?(\d{3})\b", "Boost {0}"),
    ],
    "new-balance": [
        (r"\b(\d{3,4}[a-z]{0,2})\b", "{0}"),
    ],
    "asics": [
        (r"\bgel[\s-]*nimbus\s*(\d+)?\b", "Gel-Nimbus {0}"),
        (r"\bgel[\s-]*kayano\s*(\d+)?\b", "Gel-Kayano {0}"),
        (r"\bgel[\s-]*lyte\s*(iii|v|\d+)?\b", "Gel-Lyte {0}"),
        (r"\bgel[\s-]*1130\b", "Gel-1130"),
        (r"\bgel[\s-]*quantum\s*(\d+)?\b", "Gel-Quantum {0}"),
        (r"\bgel[\s-]*([a-z0-9]+)\b", "Gel-{0}"),
        (r"\bonitsuka\s*tiger\b|\bmexico\s*66\b", "Onitsuka Tiger Mexico 66"),
    ],
    "salomon": [
        (r"\bxt[\s-]*6\b", "XT-6"),
        (r"\bacs\s*pro\b", "ACS Pro"),
        (r"\bspeedcross\s*(\d+)?\b", "Speedcross {0}"),
        (r"\bxa\s*pro\s*3d\b", "XA Pro 3D"),
    ],
    "puma": [
        (r"\bpalermo\b", "Palermo"),
        (r"\bspeedcat\b", "Speedcat"),
        (r"\bsuede\b", "Suede Classic"),
    ],
    "vans": [
        (r"\bold\s*skool\b", "Old Skool"),
        (r"\bsk8[\s-]*hi\b", "Sk8-Hi"),
        (r"\bauthentic\b", "Authentic"),
        (r"\bknu\s*skool\b", "Knu Skool"),
    ],
    "converse": [
        (r"\bchuck\s*(70|taylor)\b", "Chuck Taylor"),
        (r"\b1970s?\b", "Chuck 70"),
        (r"\ball\s*star\b", "All Star"),
    ],
    "*": [
        (r"\btriple\s*s\b", "Triple S"),
        (r"\btrack\s*(\d+)?\b", "Track {0}"),
        (r"\bclub\s*c\b", "Club C"),
        (r"\bclifton\s*(\d+)?\b", "Clifton {0}"),
    ],
}
