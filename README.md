# Sole Archive — catálogo expositivo de zapatillas

Sitio **estático** que expone un catálogo visual de zapatillas extraído de varios
álbumes de Yupoo. **No es una tienda**: no hay carrito, ni precios, ni pasarela de
pago. Solo fichas de exposición organizadas por `Marca > Modelo > Colorway`, con
las tallas detectadas en cada álbum.

```
proyecto1/
├── scraper/                 # Pipeline de extracción y normalización (Python)
│   ├── config.py            # Tiendas, cabeceras, marcas y patrones de modelo
│   ├── cleaning.py          # Limpieza de títulos, tallas, marca/modelo/colorway
│   ├── yupoo_scraper.py     # Crawler exhaustivo + descarga de imágenes
│   ├── make_sample_data.py  # Dataset de demostración (sin red)
│   └── test_parsers.py      # 26 tests de parseo y normalización
├── web/                     # Sitio estático que se publica tal cual
│   ├── index.html
│   ├── assets/css/styles.css
│   ├── assets/js/           # catalog.js · render.js · modal.js · main.js
│   ├── assets/photos/       # Fotos descargadas por el scraper
│   └── data/catalog.json    # Única fuente de datos del front-end
├── firebase.json            # Configuración de Firebase Hosting
└── netlify.toml             # Configuración de Netlify / Cloudflare Pages
```

---

## 1. Arranque rápido (2 minutos, sin scrapear)

El repositorio incluye un catálogo de demostración ya generado, con imágenes SVG
creadas localmente, para poder ver la web funcionando de inmediato:

```bash
cd web
python3 -m http.server 8000
# abre http://localhost:8000
```

> Es obligatorio servirlo por HTTP. Abrir `index.html` con doble clic (`file://`)
> falla porque el navegador bloquea los módulos ES y la lectura de `catalog.json`.

Para regenerar el dataset de demostración:

```bash
python3 scraper/make_sample_data.py
```

---

## 2. Extracción real del catálogo

### Instalación

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r scraper/requirements.txt
```

### Ejecución

```bash
# Prueba corta: 15 álbumes por tienda
python3 scraper/yupoo_scraper.py --limit-albums 15

# Catálogo completo de las 6 tiendas configuradas
python3 scraper/yupoo_scraper.py

# Solo una tienda, con log detallado
python3 scraper/yupoo_scraper.py --stores yangnuo -v
```

Salida: `web/data/catalog.json` + las fotos en `web/assets/photos/<tienda>/<álbum>/`.

### Opciones principales

| Opción | Para qué sirve |
|---|---|
| `--stores ID [ID…]` | Procesa solo las tiendas indicadas (IDs de `config.STORES`) |
| `--limit-albums N` | Límite de álbumes por tienda (pruebas rápidas) |
| `--max-images N` | Fotos guardadas por álbum (`0` = todas, por defecto 12) |
| `--image-mode` | `download` (defecto) · `weserv` · `direct` — ver sección 4 |
| `--delay 0.6` | Pausa entre peticiones HTML (subir si aparecen 429) |
| `--workers 6` | Descargas de imagen en paralelo |
| `--dry-run` | Parsea y genera el JSON sin descargar fotos |
| `--strict` | Devuelve código 1 si hubo cualquier incidencia (útil en CI) |

### Cómo se garantiza que no se salta nada

- **Todas las secciones**: recorre el listado `/albums`, las colecciones y
  categorías indicadas en `config.py` y, además, descubre automáticamente las
  categorías enlazadas en la navegación de cada tienda.
- **Todas las páginas**: lee el total del paginador (`共 N 页`) y, como respaldo,
  sigue avanzando hasta que una página deja de aportar álbumes nuevos. Una página
  que falle no aborta la sección: se registra y se continúa.
- **Todas las fotos**: primero por selectores `<img>` (`data-origin-src`,
  `data-src`…) y después con un barrido por expresión regular sobre el HTML crudo,
  que recoge las galerías inyectadas por JavaScript.
- **Deduplicación**: por ID de álbum y por hash de foto, ignorando la variante de
  resolución, de modo que una misma imagen no se cuente dos veces.
- **Auditoría**: toda incidencia queda en `.scraper-cache/errors.log` con su URL.
- **Reanudable**: relanzar el mismo comando no vuelve a descargar lo que ya está
  en disco; si se corta la conexión, basta con repetirlo.

---

## 3. Limpieza y normalización de datos

Implementada en `scraper/cleaning.py` y verificable con
`python3 scraper/cleaning.py` (muestra entradas y salidas reales).

1. **Marca**: se detecta *antes* de eliminar el chino, usando alias en ambos
   idiomas (`耐克` → Nike, `亚瑟士` → Asics). Jordan se evalúa antes que Nike.
2. **Colorways en chino**: se traducen los más frecuentes (`黑白` → Black White,
   `熊猫` → Panda, `米白` → Off White…) para no perder información al limpiar.
3. **Título**: fuera ideogramas, códigos internos del proveedor (`#8832`,
   `NO.1201`, secuencias largas de dígitos) y ruido comercial (`wholesale`,
   `top quality`, `1:1`…). El SKU oficial (`DZ5485-612`, `IE3439`) no se tira: se
   guarda en su propio campo y es buscable.
4. **Tallas**: `36-45` se expande a `[36…45]`; con medias tallas (`半码` o un
   extremo `.5`) el paso pasa a 0,5 y `36-38` da `[36, 36.5, 37, 37.5, 38]`.
   También se admiten enumeraciones (`36 37 38 39`) y se respeta la negación
   `不含半码`. Si no hay tallas en el título, el array queda vacío en lugar de
   inventarlas.
5. **Jerarquía**: `Marca > Modelo base > Colorway`. El modelo sale de una tabla de
   patrones por marca (`config.MODEL_PATTERNS`), de modo que "Dunk Low Panda" y
   "Dunk Low Grey Fog" comparten ficha.

Ejemplo real del pipeline:

```
IN : 耐克 Nike Air Max Plus Drift 黑白 36-45 货号DZ5485-612
OUT: Nike · Air Max Plus Drift · Black White
     sku=DZ5485-612  sizes=[36,37,38,39,40,41,42,43,44,45]
```

Tests:

```bash
python3 scraper/test_parsers.py      # 26 tests, sin red
```

---

## 4. El problema de las imágenes (bloqueo 403 de Yupoo)

El CDN `photo.yupoo.com` rechaza las peticiones cuyo `Referer` no pertenece al
dominio de la tienda. Si la web enlazase esas URLs directamente, el navegador
recibiría **403** y todas las fotos saldrían rotas.

**Solución adoptada (`--image-mode download`, por defecto):** el scraper descarga
cada foto enviando `Referer` y `Origin` de la tienda de origen, prueba las
variantes de resolución en orden (`origin → big → medium → small`), valida que la
respuesta sea realmente una imagen y la guarda de forma persistente en
`web/assets/photos/`. El sitio publicado sirve sus propias imágenes: **cero
dependencia de Yupoo en tiempo de ejecución**, cero 403, y funciona offline.

**Alternativa sin descarga (`--image-mode weserv`):** escribe las URLs a través
del proxy público `images.weserv.nl`, que recupera la foto desde su servidor
(donde el bloqueo de Referer no aplica) y la sirve con CORS abierto y conversión
a WebP. No requiere servidor propio, pero depende de un tercero y de que Yupoo no
bloquee su rango de IPs; útil como respaldo o para prototipar.

`--image-mode direct` deja las URLs crudas: solo sirve para depurar, el navegador
dará 403. Aun así, la web no se rompe: si una foto falla, la tarjeta muestra un
sustituto con el nombre del modelo.

---

## 5. La web

- **Estética**: oscura, minimalista, tipografías `Space Grotesk` (títulos) e
  `Inter` (texto), servidas desde Google Fonts con fallback al stack del sistema.
- **Tematización dinámica**: al cambiar de marca se reescribe la variable CSS
  `--accent` y con ella el halo de fondo, la cabecera, las insignias, los bordes
  activos y el `theme-color` del navegador.
- **Dos vistas**: *Modelos* (ficha por modelo base con tira de colorways que
  cambia la foto al pasar el ratón) y *Colorways* (rejilla plana).
- **Buscador en vivo**: sin recargar, con rebote de 120 ms, insensible a acentos
  y con lógica AND, sobre título, marca, modelo, colorway, SKU y título original.
  Atajo `/` para enfocarlo.
- **Filtros**: pestañas por marca y chips de talla, con conmutador
  *Cualquiera / Todas* para decidir cómo combinar varias tallas.
- **Visor**: alta resolución, tallas de ese colorway, miniaturas, ficha detallada
  y enlace al álbum original. Teclado: `←/→` cambia de colorway, `↑/↓` de foto,
  `Esc` cierra; con bloqueo de scroll y trampa de foco.
- **Rendimiento**: `loading="lazy"` + `decoding="async"` en todas las imágenes,
  `content-visibility: auto` en las tarjetas, revelado por `IntersectionObserver`
  (nada de listeners de scroll), scroll infinito por lotes de 24/48 y precarga de
  la foto siguiente en el visor. Sin dependencias ni build: JS vanilla en módulos.
- **Estado en la URL**: `?q=dunk&marca=nike&tallas=42,43&vista=colorways` — toda
  vista es enlazable y compartible.
- **Accesibilidad**: HTML semántico, `aria-*` en controles, foco visible, soporte
  de `prefers-reduced-motion` y sin desbordamiento horizontal a 390 px.

### Esquema de `data/catalog.json`

```jsonc
{
  "generated_at": "2026-09-11T19:40:00+00:00",
  "stats": { "stores": 6, "products": 812, "models": 240, "brands": 14, "images": 9431 },
  "stores":  [{ "id": "yangnuo", "name": "Yangnuo", "url": "https://…" }],
  "brands":  [{ "id": "nike", "name": "Nike", "accent": "#F45B26", "count": 120, "models": 32 }],
  "sizes":   [35, 36, 36.5, 37, …],
  "products": [{
    "id": "yangnuo-123456",
    "brand": "Nike", "brand_id": "nike", "accent": "#F45B26",
    "model": "Air Max Plus Drift", "model_id": "nike__air-max-plus-drift",
    "colorway": "Black White",
    "title": "Nike Air Max Plus Drift Black White",
    "raw_title": "耐克 Nike Air Max Plus Drift 黑白 36-45 货号DZ5485-612",
    "sizes": [36, 37, 38, 39, 40, 41, 42, 43, 44, 45],
    "size_label": "36-45",
    "sku": "DZ5485-612",
    "store": "yangnuo", "store_name": "Yangnuo",
    "album_url": "https://yangnuo.x.yupoo.com/albums/123456",
    "cover": "assets/photos/yangnuo/123456/001.jpg",
    "images": ["assets/photos/yangnuo/123456/001.jpg", "…"],
    "image_count": 6
  }]
}
```

El front-end solo necesita `products`, `brands` y `sizes`: cualquier otra fuente
que genere ese JSON sirve como sustituto del scraper.

---

## 6. Despliegue

Solo hay que publicar la carpeta `web/`. No hay build ni dependencias de servidor.

### Firebase Hosting

```bash
npm install -g firebase-tools
firebase login
firebase use --add           # selecciona tu proyecto (crea .firebaserc)
firebase deploy --only hosting
```

`firebase.json` ya apunta a `web/` y define caché agresiva para las fotos
(inmutables) y corta para `data/catalog.json`.

### Netlify

```bash
npm install -g netlify-cli
netlify deploy --prod        # usa publish = "web" de netlify.toml
```

O conectando el repositorio desde el panel: *build command* vacío y *publish
directory* `web`.

### Cloudflare Pages

Panel → *Create project* → conecta el repositorio → *Build command*: (vacío) →
*Build output directory*: `web`.

> **Peso del despliegue**: con 12 fotos por álbum y varios cientos de álbumes se
> pueden superar los 2-3 GB. Si te acercas a los límites del plan, baja
> `--max-images` (3-6 fotos por álbum es suficiente para un expositor) o genera el
> catálogo con `--image-mode weserv`, que no sube ninguna imagen.

### Actualizar el catálogo

```bash
python3 scraper/yupoo_scraper.py     # reanuda; solo baja lo nuevo
firebase deploy --only hosting       # o netlify deploy --prod
```

---

## 7. Personalización

- **Añadir una tienda**: nueva entrada en `config.STORES` (`id`, `name`, `base`,
  `sections`). Nada más.
- **Añadir una marca**: entrada en `config.BRANDS` con sus `aliases` (incluye los
  chinos) y su `accent`; el color se propaga solo a pestañas, insignias y halo.
- **Mejorar la agrupación**: patrones en `config.MODEL_PATTERNS`, evaluados en
  orden; el primero que casa define el modelo base.
- **Cambiar la identidad visual**: variables CSS en `:root`
  (`web/assets/css/styles.css`).

---

## 8. Aviso

Las fotografías pertenecen a sus respectivos álbumes de origen y se muestran con
fines de consulta. Respeta los términos de uso de Yupoo y de cada tienda: el
scraper incluye pausas entre peticiones y no debe lanzarse de forma agresiva.
Este proyecto no vende ni intermedia en la venta de ningún producto.
