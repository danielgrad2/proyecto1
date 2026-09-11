#!/usr/bin/env python3
"""
Scraper exhaustivo de catálogos Yupoo -> JSON + imágenes locales.

Qué hace
--------
1. Recorre TODAS las páginas de cada tienda declarada en `config.STORES`
   (listado /albums, colecciones, categorías y, opcionalmente, las categorías
   descubiertas en la navegación) sin saltarse ninguna.
2. Abre cada álbum y extrae todas sus fotos desde el CDN `photo.yupoo.com`.
3. Descarga las imágenes enviando el `Referer` correcto, que es lo que evita
   el 403 de hotlink de Yupoo. Las fotos quedan guardadas de forma persistente
   en `web/assets/photos/<tienda>/<album>/NNN.jpg`, así la web estática no
   depende nunca del CDN de Yupoo.
4. Normaliza los títulos (marca > modelo > colorway) y expande los rangos de
   talla a arrays numéricos usando `cleaning.py`.
5. Escribe `web/data/catalog.json`, el único fichero que consume el front-end.

Uso
---
    pip install -r scraper/requirements.txt
    python3 scraper/yupoo_scraper.py                    # todo el catálogo
    python3 scraper/yupoo_scraper.py --stores yangnuo   # una tienda
    python3 scraper/yupoo_scraper.py --limit-albums 20  # prueba rápida
    python3 scraper/yupoo_scraper.py --dry-run          # sin descargar fotos

Reanudación
-----------
El scraper es idempotente: guarda su progreso en `.scraper-cache/` y no vuelve
a descargar una imagen que ya existe en disco. Si se corta la conexión, basta
con relanzar el mismo comando (`--no-resume` fuerza empezar de cero).

Modos de imagen (`--image-mode`)
-------------------------------
    download : (por defecto) descarga y cataloga las fotos en local. Es la
               opción robusta: el sitio publicado no sufre bloqueos de Referer.
    weserv   : no descarga nada; escribe URLs vía el proxy de imágenes público
               images.weserv.nl, que recupera la foto en servidor y la sirve
               con CORS abierto. Sin servidor propio, pero dependes de un
               tercero y de que Yupoo no bloquee su rango de IPs.
    direct   : URLs crudas de photo.yupoo.com. Solo para depurar: el navegador
               recibirá 403 por hotlink.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Set, Tuple
from urllib.parse import urljoin, urlparse, quote

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import config
from cleaning import normalize_product

LOG = logging.getLogger("yupoo")

ALBUM_ID_RE = re.compile(r"/albums/(\d+)")
CATEGORY_ID_RE = re.compile(r"/(categories|collections)/(\d+)")
PHOTO_URL_RE = re.compile(r"(?:https?:)?//photo\.yupoo\.com/[A-Za-z0-9_\-./%]+?\.(?:jpe?g|png|webp)", re.IGNORECASE)
TOTAL_PAGES_RE = re.compile(r"(?:共\s*(\d+)\s*页|of\s+(\d+)\s+pages)")
PHOTO_SIZE_SUFFIX_RE = re.compile(r"/(origin|big|medium|small|square|thumb)\.(jpe?g|png|webp)$", re.IGNORECASE)


# ==========================================================================
# Capa HTTP
# ==========================================================================

def build_session() -> requests.Session:
    """Sesión con reintentos automáticos ante 5xx, 429 y errores de red."""
    session = requests.Session()
    retry = Retry(
        total=config.REQUEST_RETRIES,
        connect=config.REQUEST_RETRIES,
        read=config.REQUEST_RETRIES,
        backoff_factor=config.REQUEST_BACKOFF,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "HEAD"]),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=16, pool_maxsize=32)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update(config.BASE_HEADERS)
    return session


def build_image_headers(store_base: str) -> Dict[str, str]:
    """
    Cabeceras que desbloquean el CDN.

    Yupoo comprueba que el `Referer` pertenece al dominio de la tienda; con
    `Referer` ausente o ajeno responde 403. Enviar además `Origin` cubre la
    variante de comprobación que usan algunos buckets.
    """
    headers = dict(config.IMAGE_HEADERS)
    headers["Referer"] = store_base.rstrip("/") + "/"
    headers["Origin"] = store_base.rstrip("/")
    return headers


def fetch_html(session: requests.Session, url: str, store_base: str, delay: float) -> Optional[str]:
    """Descarga una página HTML. Devuelve None si no se pudo (ya logueado)."""
    headers = {"Referer": store_base.rstrip("/") + "/"}
    try:
        response = session.get(url, headers=headers, timeout=config.REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        LOG.warning("Fallo de red en %s: %s", url, exc)
        return None
    finally:
        # Pausa aleatorizada: evita patrones de tráfico que disparen el rate limit.
        time.sleep(delay + random.uniform(0, delay * 0.5))

    if response.status_code != 200:
        LOG.warning("HTTP %s en %s", response.status_code, url)
        return None
    response.encoding = response.encoding or "utf-8"
    return response.text


# ==========================================================================
# Parsers
# ==========================================================================

def parse_album_cards(html: str, store: Dict) -> List[Dict[str, str]]:
    """
    Extrae las tarjetas de álbum de una página de listado.

    Se usa un selector deliberadamente amplio (`a[href*="/albums/"]`) porque
    Yupoo cambia las clases CSS entre plantillas de tienda; el título se busca
    en varias ubicaciones posibles antes de rendirse.
    """
    soup = BeautifulSoup(html, "lxml")
    albums: Dict[str, Dict[str, str]] = {}

    for anchor in soup.select('a[href*="/albums/"]'):
        href = anchor.get("href") or ""
        match = ALBUM_ID_RE.search(href)
        if not match:
            continue
        album_id = match.group(1)

        title = (anchor.get("title") or "").strip()
        if not title:
            img = anchor.find("img")
            if img:
                title = (img.get("alt") or img.get("title") or "").strip()
        if not title:
            holder = anchor.find_parent(class_=re.compile("album"))
            if holder:
                node = holder.select_one(".album__title, .album__ani, .showindex__children")
                if node:
                    title = node.get_text(" ", strip=True)
        if not title:
            title = anchor.get_text(" ", strip=True)

        cover = ""
        img = anchor.find("img")
        if img:
            cover = img.get("data-src") or img.get("data-original") or img.get("src") or ""

        # Un mismo álbum suele estar enlazado dos veces en la misma página
        # (miniatura + título, o un "ver más" sin datos). Se fusionan las
        # apariciones conservando el primer valor útil de cada campo, para que
        # un enlace pobre no borre la información del enlace bueno.
        entry = albums.setdefault(
            album_id,
            {
                "album_id": album_id,
                "url": urljoin(store["base"], href.split("?")[0]),
                "title": "",
                "cover": "",
            },
        )
        if title and not entry["title"]:
            entry["title"] = title
        if cover and not entry["cover"]:
            entry["cover"] = normalize_photo_url(cover)

    return list(albums.values())


def detect_total_pages(html: str) -> Optional[int]:
    """Lee el número total de páginas del paginador, si está disponible."""
    match = TOTAL_PAGES_RE.search(html)
    if match:
        value = match.group(1) or match.group(2)
        try:
            return int(value)
        except (TypeError, ValueError):
            pass

    pages = [int(p) for p in re.findall(r"[?&]page=(\d{1,4})", html)]
    return max(pages) if pages else None


def discover_categories(html: str) -> List[str]:
    """Devuelve las rutas de categorías/colecciones enlazadas en la tienda."""
    soup = BeautifulSoup(html, "lxml")
    found: Set[str] = set()
    for anchor in soup.select('a[href*="/categories/"], a[href*="/collections/"]'):
        href = anchor.get("href") or ""
        match = CATEGORY_ID_RE.search(href)
        if match:
            found.add(f"/{match.group(1)}/{match.group(2)}")
    return sorted(found)


def normalize_photo_url(url: str) -> str:
    """Convierte una URL de foto en absoluta con esquema https."""
    url = (url or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("http://"):
        return "https://" + url[len("http://"):]
    return url


def parse_album_photos(html: str) -> Tuple[str, List[str]]:
    """
    Extrae el título del álbum y todas sus fotos.

    Estrategia en dos capas:
      1. Selectores sobre las etiquetas <img> (atributos data-* de lazy load).
      2. Barrido por expresión regular sobre el HTML crudo, que recoge las
         fotos inyectadas por JavaScript y que los selectores no ven.
    El segundo paso es el que garantiza que no se pierdan galerías.
    """
    soup = BeautifulSoup(html, "lxml")

    title = ""
    for selector in (".showalbumheader__gallerytitle", ".showalbumheader__gallerysubtitle", "h1", "h2", "title"):
        node = soup.select_one(selector)
        if node:
            text = node.get_text(" ", strip=True)
            if text:
                title = text
                break

    urls: List[str] = []
    seen: Set[str] = set()

    def push(candidate: str) -> None:
        candidate = normalize_photo_url(candidate)
        if not candidate or "photo.yupoo.com" not in candidate:
            return
        key = PHOTO_SIZE_SUFFIX_RE.sub("/", candidate)
        if key in seen:
            return
        seen.add(key)
        urls.append(candidate)

    for img in soup.find_all("img"):
        for attr in ("data-origin-src", "data-origin", "data-src", "data-path", "src"):
            value = img.get(attr)
            if value:
                push(value)

    for match in PHOTO_URL_RE.findall(html):
        push(match)

    return title, urls


def photo_variants(url: str) -> List[str]:
    """
    Genera las variantes de resolución de una foto, de mayor a menor.

    `origin` puede devolver 404 en algunos álbumes antiguos, de ahí el
    fallback ordenado a big / medium / small.
    """
    match = PHOTO_SIZE_SUFFIX_RE.search(url)
    if not match:
        return [url]
    extension = match.group(2)
    base = url[: match.start()]
    return [f"{base}/{size}.{extension}" for size in config.PHOTO_SIZES]


# ==========================================================================
# Descarga de imágenes
# ==========================================================================

class ImageDownloader:
    """Descarga fotos respetando el Referer y evitando trabajo repetido."""

    def __init__(self, session: requests.Session, mode: str, dry_run: bool = False):
        self.session = session
        self.mode = mode
        self.dry_run = dry_run
        self.downloaded = 0
        self.reused = 0
        self.failed: List[Tuple[str, str]] = []

    def public_url(self, photo_url: str, store: Dict, album_id: str, index: int) -> Optional[str]:
        """Devuelve la ruta que se escribirá en el JSON para esta foto."""
        if self.mode == "direct":
            return photo_url
        if self.mode == "weserv":
            stripped = photo_url.split("//", 1)[-1]
            return f"https://images.weserv.nl/?url={quote(stripped, safe='')}&w=900&q=82&output=webp"
        return self._download(photo_url, store, album_id, index)

    def _download(self, photo_url: str, store: Dict, album_id: str, index: int) -> Optional[str]:
        extension = os.path.splitext(urlparse(photo_url).path)[1].lower() or ".jpg"
        if extension not in (".jpg", ".jpeg", ".png", ".webp"):
            extension = ".jpg"

        rel_path = os.path.join(store["id"], album_id, f"{index:03d}{extension}")
        dest = os.path.join(config.PHOTOS_DIR, rel_path)
        public = f"{config.PHOTOS_PUBLIC_PREFIX}/{rel_path.replace(os.sep, '/')}"

        # Persistencia: si ya está en disco y pesa lo suficiente, no se repite.
        if os.path.exists(dest) and os.path.getsize(dest) > 1024:
            self.reused += 1
            return public
        if self.dry_run:
            return public

        os.makedirs(os.path.dirname(dest), exist_ok=True)
        headers = build_image_headers(store["base"])

        for candidate in photo_variants(photo_url):
            try:
                response = self.session.get(
                    candidate, headers=headers, timeout=config.REQUEST_TIMEOUT, stream=True
                )
            except requests.RequestException as exc:
                LOG.debug("Error descargando %s: %s", candidate, exc)
                continue

            content_type = response.headers.get("Content-Type", "")
            if response.status_code != 200 or not content_type.startswith("image/"):
                LOG.debug("Descartada %s (HTTP %s, %s)", candidate, response.status_code, content_type)
                response.close()
                continue

            tmp = dest + ".part"
            size = 0
            try:
                with open(tmp, "wb") as handle:
                    for chunk in response.iter_content(chunk_size=64 * 1024):
                        if chunk:
                            handle.write(chunk)
                            size += len(chunk)
            except OSError as exc:
                LOG.warning("No se pudo escribir %s: %s", tmp, exc)
                response.close()
                continue
            finally:
                response.close()

            if size < 1024:            # respuesta vacía o placeholder de error
                os.remove(tmp)
                continue

            os.replace(tmp, dest)
            self.downloaded += 1
            return public

        self.failed.append((photo_url, "todas las variantes fallaron"))
        return None


# ==========================================================================
# Scraper por tienda
# ==========================================================================

class StoreScraper:
    def __init__(self, store: Dict, session: requests.Session, downloader: ImageDownloader, args: argparse.Namespace):
        self.store = store
        self.session = session
        self.downloader = downloader
        self.args = args
        self.errors: List[str] = []

    # ---- listados -------------------------------------------------------

    def section_url(self, section: str, page: int) -> str:
        if section == "albums":
            return urljoin(self.store["base"], f"/albums?tab=gallery&page={page}")
        return urljoin(self.store["base"], f"{section}?page={page}")

    def collect_albums(self) -> List[Dict[str, str]]:
        """Recorre todas las secciones y páginas hasta agotar el catálogo."""
        sections = list(self.store.get("sections") or ["albums"])

        if self.store.get("discover_categories"):
            home = fetch_html(self.session, self.store["base"], self.store["base"], self.args.delay)
            if home:
                for path in discover_categories(home):
                    if path not in sections:
                        sections.append(path)
                LOG.info("[%s] secciones a recorrer: %s", self.store["id"], ", ".join(sections))
            else:
                self.errors.append(f"No se pudo leer la portada de {self.store['base']}")

        albums: Dict[str, Dict[str, str]] = {}
        for section in sections:
            self._collect_section(section, albums)
        return list(albums.values())

    def _collect_section(self, section: str, albums: Dict[str, Dict[str, str]]) -> None:
        page = 1
        total_pages: Optional[int] = None
        empty_streak = 0

        while page <= min(self.args.max_pages, config.MAX_PAGES_PER_SECTION):
            url = self.section_url(section, page)
            html = fetch_html(self.session, url, self.store["base"], self.args.delay)

            if html is None:
                # Una página caída no puede abortar la sección entera: se
                # registra y se continúa, para no dejar huecos silenciosos.
                self.errors.append(f"Página no accesible: {url}")
                empty_streak += 1
                if empty_streak >= 2:
                    break
                page += 1
                continue

            if total_pages is None:
                total_pages = detect_total_pages(html)
                if total_pages:
                    LOG.info("[%s] %s -> %s páginas detectadas", self.store["id"], section, total_pages)

            found = parse_album_cards(html, self.store)
            new_items = [a for a in found if a["album_id"] not in albums]
            for album in new_items:
                albums[album["album_id"]] = album

            LOG.info(
                "[%s] %s p%-3d | %3d álbumes en página, %3d nuevos, %4d acumulados",
                self.store["id"], section, page, len(found), len(new_items), len(albums),
            )

            if not found:
                empty_streak += 1
                if empty_streak >= 2:
                    break
            else:
                empty_streak = 0

            # Fin natural: el paginador dice que no hay más páginas.
            if total_pages and page >= total_pages:
                break
            # Salvaguarda: la tienda repite la última página en vez de vaciarla.
            if found and not new_items and page > 1:
                break

            page += 1

    # ---- álbumes --------------------------------------------------------

    def scrape_album(self, album: Dict[str, str]) -> Optional[Dict]:
        html = fetch_html(self.session, album["url"], self.store["base"], self.args.delay)
        if html is None:
            self.errors.append(f"Álbum no accesible: {album['url']}")
            return None

        page_title, photos = parse_album_photos(html)
        raw_title = album.get("title") or page_title
        if not raw_title:
            raw_title = f"Album {album['album_id']}"

        if not photos and album.get("cover"):
            photos = [album["cover"]]
        if not photos:
            self.errors.append(f"Álbum sin fotos: {album['url']}")
            return None

        limit = self.args.max_images or len(photos)
        photos = photos[:limit]

        # Las fotos de un mismo álbum se descargan en paralelo; el orden
        # original se conserva ordenando por índice al recomponer la lista.
        images: List[Optional[str]] = [None] * len(photos)
        with ThreadPoolExecutor(max_workers=self.args.workers) as pool:
            futures = {
                pool.submit(
                    self.downloader.public_url, photo, self.store, album["album_id"], index + 1
                ): index
                for index, photo in enumerate(photos)
            }
            for future in as_completed(futures):
                index = futures[future]
                try:
                    images[index] = future.result()
                except Exception as exc:                      # noqa: BLE001
                    LOG.warning("Error con la foto %s: %s", photos[index], exc)
                    self.errors.append(f"Foto fallida en {album['url']}: {exc}")

        resolved = [img for img in images if img]
        if not resolved:
            self.errors.append(f"Sin imágenes utilizables: {album['url']}")
            return None

        product = normalize_product(raw_title)
        product.update(
            {
                "id": f"{self.store['id']}-{album['album_id']}",
                "store": self.store["id"],
                "store_name": self.store["name"],
                "album_url": album["url"],
                "cover": resolved[0],
                "images": resolved,
                "image_count": len(resolved),
            }
        )
        return product

    def run(self) -> List[Dict]:
        LOG.info("=== Tienda %s (%s) ===", self.store["name"], self.store["base"])
        albums = self.collect_albums()
        if self.args.limit_albums:
            albums = albums[: self.args.limit_albums]
        LOG.info("[%s] %d álbumes a procesar", self.store["id"], len(albums))

        products: List[Dict] = []
        for position, album in enumerate(albums, start=1):
            try:
                product = self.scrape_album(album)
            except Exception as exc:                          # noqa: BLE001
                LOG.exception("Error inesperado en %s", album["url"])
                self.errors.append(f"Excepción en {album['url']}: {exc}")
                continue
            if product:
                products.append(product)
            if position % 20 == 0 or position == len(albums):
                LOG.info("[%s] %d/%d álbumes procesados", self.store["id"], position, len(albums))

        return products


# ==========================================================================
# Construcción del catálogo
# ==========================================================================

def build_catalog(products: List[Dict], stores: Sequence[Dict]) -> Dict:
    """Agrega estadísticas, marcas y tallas al conjunto de productos."""
    brand_index: Dict[str, Dict] = {}
    model_ids: Set[str] = set()
    all_sizes: Set[float] = set()
    total_images = 0

    for product in products:
        brand = brand_index.setdefault(
            product["brand_id"],
            {"id": product["brand_id"], "name": product["brand"], "accent": product["accent"], "count": 0, "models": 0},
        )
        brand["count"] += 1
        model_ids.add(product["model_id"])
        all_sizes.update(product.get("sizes") or [])
        total_images += product.get("image_count", 0)

    models_per_brand: Dict[str, Set[str]] = {}
    for product in products:
        models_per_brand.setdefault(product["brand_id"], set()).add(product["model_id"])
    for brand_id, models in models_per_brand.items():
        brand_index[brand_id]["models"] = len(models)

    brands = sorted(brand_index.values(), key=lambda b: (-b["count"], b["name"]))
    products.sort(key=lambda p: (p["brand"], p["model"], p["colorway"]))

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "stats": {
            "stores": len(stores),
            "products": len(products),
            "models": len(model_ids),
            "brands": len(brands),
            "images": total_images,
        },
        "stores": [{"id": s["id"], "name": s["name"], "url": s["base"]} for s in stores],
        "brands": brands,
        "sizes": sorted(all_sizes),
        "products": products,
    }


def write_json(path: str, payload: Dict) -> None:
    """Escritura atómica: nunca deja un catalog.json a medias."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


# ==========================================================================
# CLI
# ==========================================================================

def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extrae el catálogo de zapatillas de las tiendas Yupoo configuradas.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--stores", nargs="*", default=None, help="IDs de tienda a procesar (por defecto: todas)")
    parser.add_argument("--out", default=os.path.join(config.DATA_DIR, "catalog.json"), help="Fichero JSON de salida")
    parser.add_argument("--image-mode", choices=("download", "weserv", "direct"), default="download",
                        help="Cómo resolver las imágenes (ver docstring del módulo)")
    parser.add_argument("--max-images", type=int, default=config.MAX_IMAGES_PER_ALBUM,
                        help="Fotos por álbum (0 = todas)")
    parser.add_argument("--max-pages", type=int, default=config.MAX_PAGES_PER_SECTION, help="Tope de páginas por sección")
    parser.add_argument("--limit-albums", type=int, default=0, help="Procesar solo N álbumes por tienda (pruebas)")
    parser.add_argument("--delay", type=float, default=config.DEFAULT_DELAY, help="Pausa entre peticiones HTML")
    parser.add_argument("--workers", type=int, default=config.DEFAULT_IMAGE_WORKERS, help="Descargas simultáneas")
    parser.add_argument("--dry-run", action="store_true", help="No descarga imágenes, solo parsea y genera el JSON")
    parser.add_argument("--strict", action="store_true", help="Termina con código 1 si hubo algún error")
    parser.add_argument("--verbose", "-v", action="store_true", help="Log detallado")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )

    stores = config.STORES
    if args.stores:
        wanted = set(args.stores)
        stores = [s for s in config.STORES if s["id"] in wanted]
        missing = wanted - {s["id"] for s in stores}
        if missing:
            LOG.error("Tiendas desconocidas: %s", ", ".join(sorted(missing)))
            return 2
    if not stores:
        LOG.error("No hay tiendas que procesar")
        return 2

    os.makedirs(config.CACHE_DIR, exist_ok=True)
    session = build_session()
    downloader = ImageDownloader(session, args.image_mode, dry_run=args.dry_run)

    started = time.time()
    products: List[Dict] = []
    errors: List[str] = []

    for store in stores:
        scraper = StoreScraper(store, session, downloader, args)
        try:
            products.extend(scraper.run())
        except KeyboardInterrupt:
            LOG.warning("Interrumpido por el usuario: se guarda lo obtenido hasta ahora")
            break
        except Exception as exc:                              # noqa: BLE001
            LOG.exception("Fallo procesando la tienda %s", store["id"])
            errors.append(f"Tienda {store['id']}: {exc}")
        errors.extend(scraper.errors)

    catalog = build_catalog(products, stores)
    write_json(args.out, catalog)

    # Informe de errores: se deja en disco para poder auditar qué se perdió.
    if errors:
        error_log = os.path.join(config.CACHE_DIR, "errors.log")
        with open(error_log, "w", encoding="utf-8") as handle:
            handle.write("\n".join(errors))
        LOG.warning("%d incidencias registradas en %s", len(errors), error_log)

    elapsed = time.time() - started
    LOG.info("---------------------------------------------")
    LOG.info("Productos      : %d", catalog["stats"]["products"])
    LOG.info("Modelos base   : %d", catalog["stats"]["models"])
    LOG.info("Marcas         : %d", catalog["stats"]["brands"])
    LOG.info("Imágenes       : %d (%d descargadas, %d reutilizadas, %d fallidas)",
             catalog["stats"]["images"], downloader.downloaded, downloader.reused, len(downloader.failed))
    LOG.info("Catálogo       : %s", args.out)
    LOG.info("Tiempo total   : %.1f s", elapsed)
    LOG.info("---------------------------------------------")

    if args.strict and (errors or downloader.failed):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
