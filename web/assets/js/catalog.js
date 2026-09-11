/**
 * catalog.js — capa de datos.
 *
 * Carga `data/catalog.json`, construye el índice de búsqueda y expone las
 * operaciones puras de filtrado, agrupación y ordenación. No toca el DOM.
 */

const DATA_URL = 'data/catalog.json';

/** Quita acentos y pasa a minúsculas, para que "gel nimbus" encuentre "Gel-Nimbus". */
export function normalizeText(value) {
  return String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}

/** Formatea una talla con la coma decimal española: 36.5 -> "36,5". */
export function formatSize(size) {
  return Number.isInteger(size) ? String(size) : String(size).replace('.', ',');
}

/**
 * Etiqueta compacta de un conjunto de tallas.
 * Si el rango es continuo devuelve "36–45"; si no, "36–45 (18 tallas)".
 */
export function formatSizeRange(sizes) {
  if (!sizes || !sizes.length) return 'Tallas sin especificar';
  const min = sizes[0];
  const max = sizes[sizes.length - 1];
  if (sizes.length === 1) return `Talla ${formatSize(min)}`;
  const isContiguousIntegers = sizes.every(Number.isInteger) && sizes.length === max - min + 1;
  const range = `${formatSize(min)}–${formatSize(max)}`;
  return isContiguousIntegers ? range : `${range} · ${sizes.length} tallas`;
}

/** Descarga el catálogo y prepara los productos para su uso en la UI. */
export async function loadCatalog() {
  const response = await fetch(DATA_URL, { cache: 'no-cache' });
  if (!response.ok) {
    throw new Error(`No se pudo leer ${DATA_URL} (HTTP ${response.status})`);
  }

  const catalog = await response.json();
  if (!catalog || !Array.isArray(catalog.products)) {
    throw new Error('El catálogo no tiene el formato esperado (falta "products").');
  }

  catalog.products.forEach((product, index) => {
    product.order = index;
    product.sizes = Array.isArray(product.sizes) ? product.sizes : [];
    product.images = Array.isArray(product.images) && product.images.length
      ? product.images
      : [product.cover].filter(Boolean);
    product.sizeSet = new Set(product.sizes);
    // Índice de búsqueda: incluye el título crudo para poder localizar una
    // referencia por su código de proveedor o por su nombre original.
    product.haystack = normalizeText([
      product.title, product.brand, product.model, product.colorway,
      product.sku, product.store_name, product.raw_title,
    ].filter(Boolean).join(' '));
  });

  return catalog;
}

/**
 * Aplica búsqueda + marca + tallas.
 * La búsqueda exige que TODOS los términos aparezcan (AND), lo que hace que
 * "nike dunk panda" acote de verdad en vez de devolver todo lo de Nike.
 */
export function filterProducts(products, state) {
  const terms = normalizeText(state.query).split(/\s+/).filter(Boolean);
  const sizes = [...state.sizes];

  return products.filter((product) => {
    if (state.brand !== 'all' && product.brand_id !== state.brand) return false;

    if (sizes.length) {
      const matches = state.sizeMatch === 'all'
        ? sizes.every((size) => product.sizeSet.has(size))
        : sizes.some((size) => product.sizeSet.has(size));
      if (!matches) return false;
    }

    return terms.every((term) => product.haystack.includes(term));
  });
}

/** Agrupa colorways bajo su modelo base: Marca > Modelo > Variaciones. */
export function groupByModel(products) {
  const groups = new Map();

  products.forEach((product) => {
    let group = groups.get(product.model_id);
    if (!group) {
      group = {
        id: product.model_id,
        brand: product.brand,
        brand_id: product.brand_id,
        model: product.model,
        accent: product.accent,
        colorways: [],
        sizeSet: new Set(),
        order: product.order,
        imageCount: 0,
      };
      groups.set(product.model_id, group);
    }
    group.colorways.push(product);
    group.imageCount += product.images.length;
    product.sizes.forEach((size) => group.sizeSet.add(size));
  });

  return [...groups.values()].map((group) => ({
    ...group,
    sizes: [...group.sizeSet].sort((a, b) => a - b),
  }));
}

/** Ordena tanto colorways sueltos como grupos de modelo. */
export function sortItems(items, sort, view) {
  const list = [...items];
  const isGroup = view === 'models';

  switch (sort) {
    case 'model':
      return list.sort((a, b) =>
        (a.model || '').localeCompare(b.model || '', 'es') ||
        (a.colorway || '').localeCompare(b.colorway || '', 'es'));
    case 'colorways':
      // Un grupo cuenta sus colorways; un colorway suelto, sus fotografías
      // (los grupos no tienen `images`, de ahí la rama explícita).
      return list.sort((a, b) => {
        const left = isGroup ? a.colorways.length : a.images.length;
        const right = isGroup ? b.colorways.length : b.images.length;
        return right - left || (a.model || '').localeCompare(b.model || '', 'es');
      });
    case 'sizes':
      return list.sort((a, b) => b.sizes.length - a.sizes.length || a.order - b.order);
    case 'images':
      return list.sort((a, b) =>
        (isGroup ? b.imageCount - a.imageCount : b.images.length - a.images.length) || a.order - b.order);
    default:
      // Orden del catálogo: marca, modelo y colorway (ya viene así del scraper).
      return list.sort((a, b) => a.order - b.order);
  }
}

/** Resumen numérico del subconjunto visible, para la cabecera. */
export function summarize(products) {
  const models = new Set();
  const brands = new Set();
  let images = 0;
  products.forEach((product) => {
    models.add(product.model_id);
    brands.add(product.brand_id);
    images += product.images.length;
  });
  return { colorways: products.length, models: models.size, brands: brands.size, images };
}
