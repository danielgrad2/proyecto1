/**
 * main.js — orquestación de la aplicación.
 *
 * Mantiene el estado (búsqueda, marca, tallas, vista, orden), lo sincroniza
 * con la URL para que cualquier vista sea compartible, pinta por lotes con
 * scroll infinito y aplica la tematización dinámica por marca.
 */

import {
  loadCatalog, filterProducts, groupByModel, sortItems, summarize, formatSize,
} from './catalog.js';
import {
  renderBrandTabs, renderSizeFilters, renderStats, renderSkeletons,
  appendChunk, createColorwayCard, createModelCard,
} from './render.js';
import { Viewer } from './modal.js';

const CHUNK = { models: 24, colorways: 48 };
const DEFAULT_ACCENT = '#f45b26';

const dom = {
  results: document.getElementById('results'),
  search: document.getElementById('search'),
  searchClear: document.getElementById('searchClear'),
  brandTabs: document.getElementById('brandTabs'),
  sizeFilters: document.getElementById('sizeFilters'),
  sortSelect: document.getElementById('sortSelect'),
  resultCount: document.getElementById('resultCount'),
  clearFilters: document.getElementById('clearFilters'),
  emptyState: document.getElementById('emptyState'),
  errorState: document.getElementById('errorState'),
  errorText: document.getElementById('errorText'),
  sentinel: document.getElementById('sentinel'),
  loadMoreHint: document.getElementById('loadMoreHint'),
  heroStats: document.getElementById('heroStats'),
  heroEyebrow: document.getElementById('heroEyebrow'),
  heroAccent: document.getElementById('heroAccent'),
  heroLead: document.getElementById('heroLead'),
  footerMeta: document.getElementById('footerMeta'),
  filters: document.querySelector('.filters'),
};

const state = {
  query: '',
  brand: 'all',
  sizes: new Set(),
  sizeMatch: 'any',
  view: 'models',
  sort: 'default',
};

let catalog = null;
let viewer = null;
let visibleItems = [];   // grupos o colorways, según la vista
let flatColorways = [];  // colorways en orden de pintado (contexto del visor)
let rendered = 0;

/* ==========================================================================
   Tematización dinámica
   ========================================================================== */

/** Convierte "#F45B26" en "244, 91, 38" para poder modular su opacidad. */
function hexToRgb(hex) {
  const clean = hex.replace('#', '');
  const full = clean.length === 3 ? clean.split('').map((c) => c + c).join('') : clean;
  const value = parseInt(full, 16);
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
}

function applyAccent(accent) {
  const [r, g, b] = hexToRgb(accent || DEFAULT_ACCENT);
  document.documentElement.style.setProperty('--accent', accent || DEFAULT_ACCENT);
  document.documentElement.style.setProperty('--accent-soft', `rgba(${r}, ${g}, ${b}, 0.14)`);
  const themeColor = document.querySelector('meta[name="theme-color"]');
  if (themeColor) themeColor.setAttribute('content', state.brand === 'all' ? '#08080b' : accent);
}

function updateHero() {
  const brand = catalog.brands.find((item) => item.id === state.brand);

  if (brand) {
    applyAccent(brand.accent);
    dom.heroEyebrow.textContent = `Catálogo expositivo · ${brand.name}`;
    dom.heroAccent.textContent = brand.name;
    dom.heroLead.textContent = `${brand.count} colorways de ${brand.name} repartidos en `
      + `${brand.models} modelos base, con las tallas detectadas en cada álbum.`;
    document.title = `${brand.name} · Sole Archive`;
  } else {
    applyAccent(DEFAULT_ACCENT);
    dom.heroEyebrow.textContent = 'Catálogo expositivo';
    dom.heroAccent.textContent = 'zapatillas';
    dom.heroLead.textContent = 'Galería de consulta organizada por marca, modelo y colorway, '
      + 'con las tallas detectadas de cada referencia. Sin carrito, sin precios: solo exposición.';
    document.title = 'Sole Archive · Catálogo expositivo de zapatillas';
  }
}

/* ==========================================================================
   Estado <-> URL
   ========================================================================== */

function readStateFromUrl() {
  const params = new URLSearchParams(window.location.search);
  state.query = params.get('q') || '';
  state.brand = params.get('marca') || 'all';
  state.sizeMatch = params.get('coincidencia') === 'all' ? 'all' : 'any';
  state.view = params.get('vista') === 'colorways' ? 'colorways' : 'models';
  state.sort = params.get('orden') || 'default';
  const sizes = params.get('tallas');
  if (sizes) {
    sizes.split(',').map(Number).filter((size) => !Number.isNaN(size)).forEach((size) => state.sizes.add(size));
  }
}

function writeStateToUrl() {
  const params = new URLSearchParams();
  if (state.query) params.set('q', state.query);
  if (state.brand !== 'all') params.set('marca', state.brand);
  if (state.sizes.size) params.set('tallas', [...state.sizes].sort((a, b) => a - b).join(','));
  if (state.sizeMatch !== 'any') params.set('coincidencia', state.sizeMatch);
  if (state.view !== 'models') params.set('vista', state.view);
  if (state.sort !== 'default') params.set('orden', state.sort);

  const query = params.toString();
  try {
    window.history.replaceState(null, '', query ? `?${query}` : window.location.pathname);
  } catch (error) {
    // Contextos sin acceso al historial (file://, iframe aislado, vista previa
    // incrustada): la sincronía con la URL es un extra, nunca un bloqueo.
  }
}

function hasActiveFilters() {
  return Boolean(state.query) || state.brand !== 'all' || state.sizes.size > 0;
}

/* ==========================================================================
   Pintado
   ========================================================================== */

function openViewer(product) {
  const index = flatColorways.indexOf(product);
  viewer.open(flatColorways, index >= 0 ? index : 0, 0);
}

function renderNextChunk() {
  const size = CHUNK[state.view];
  const batch = visibleItems.slice(rendered, rendered + size);
  if (!batch.length) {
    dom.loadMoreHint.hidden = true;
    return;
  }

  appendChunk(
    dom.results,
    batch,
    state.view === 'models'
      ? (group) => createModelCard(group, openViewer)
      : (product) => createColorwayCard(product, openViewer),
  );

  rendered += batch.length;
  dom.loadMoreHint.hidden = rendered >= visibleItems.length;
}

function updateCounters(products) {
  const stats = summarize(products);
  const shown = state.view === 'models' ? stats.models : stats.colorways;
  const noun = state.view === 'models'
    ? (shown === 1 ? 'modelo' : 'modelos')
    : (shown === 1 ? 'colorway' : 'colorways');

  dom.resultCount.innerHTML = '';
  const strong = document.createElement('strong');
  strong.textContent = String(shown);
  dom.resultCount.append(strong, document.createTextNode(` ${noun}`));

  if (state.view === 'models' && stats.colorways !== stats.models) {
    dom.resultCount.append(document.createTextNode(` · ${stats.colorways} colorways`));
  }
  dom.resultCount.append(document.createTextNode(` · ${stats.images} fotografías`));

  renderStats(dom.heroStats, [
    ['Modelos', String(stats.models)],
    ['Colorways', String(stats.colorways)],
    ['Marcas', String(stats.brands)],
    ['Fotografías', String(stats.images)],
  ]);

  dom.clearFilters.hidden = !hasActiveFilters();
}

function apply({ syncUrl = true } = {}) {
  const products = filterProducts(catalog.products, state);

  if (state.view === 'models') {
    const groups = sortItems(groupByModel(products), state.sort, 'models');
    visibleItems = groups;
    flatColorways = groups.flatMap((group) => group.colorways);
  } else {
    visibleItems = sortItems(products, state.sort, 'colorways');
    flatColorways = visibleItems;
  }

  dom.results.classList.toggle('results--models', state.view === 'models');
  dom.results.replaceChildren();
  dom.results.setAttribute('aria-busy', 'false');
  rendered = 0;

  dom.emptyState.hidden = visibleItems.length > 0;
  renderNextChunk();
  updateCounters(products);
  updateHero();

  if (syncUrl) writeStateToUrl();
}

/* ==========================================================================
   Eventos
   ========================================================================== */

function debounce(fn, wait = 120) {
  let timer = null;
  return (...args) => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => fn(...args), wait);
  };
}

function bindEvents() {
  // Búsqueda en vivo (sin recargar, con rebote para no repintar en cada tecla).
  const onSearch = debounce(() => {
    state.query = dom.search.value.trim();
    dom.searchClear.hidden = !dom.search.value;
    apply();
  });
  dom.search.addEventListener('input', onSearch);
  dom.searchClear.addEventListener('click', () => {
    dom.search.value = '';
    state.query = '';
    dom.searchClear.hidden = true;
    dom.search.focus();
    apply();
  });

  // Atajo: "/" enfoca el buscador desde cualquier parte de la página.
  document.addEventListener('keydown', (event) => {
    if (event.key === '/' && document.activeElement !== dom.search && !viewer.isOpen) {
      event.preventDefault();
      dom.search.focus();
    }
  });

  document.querySelectorAll('.viewswitch__btn').forEach((button) => {
    button.addEventListener('click', () => {
      state.view = button.dataset.view;
      document.querySelectorAll('.viewswitch__btn').forEach((node) => {
        const active = node === button;
        node.classList.toggle('is-active', active);
        node.setAttribute('aria-pressed', String(active));
      });
      apply();
    });
  });

  document.querySelectorAll('[data-size-match]').forEach((button) => {
    button.addEventListener('click', () => {
      state.sizeMatch = button.dataset.sizeMatch;
      document.querySelectorAll('[data-size-match]').forEach((node) => {
        const active = node === button;
        node.classList.toggle('is-active', active);
        node.setAttribute('aria-pressed', String(active));
      });
      apply();
    });
  });

  dom.sortSelect.addEventListener('change', () => {
    state.sort = dom.sortSelect.value;
    apply();
  });

  dom.clearFilters.addEventListener('click', resetFilters);
  dom.emptyState.querySelector('[data-action="reset"]').addEventListener('click', resetFilters);

  // Scroll infinito: el centinela pide el siguiente lote antes de llegar al final.
  new IntersectionObserver((entries) => {
    if (entries.some((entry) => entry.isIntersecting) && rendered < visibleItems.length) {
      renderNextChunk();
    }
  }, { rootMargin: '600px 0px' }).observe(dom.sentinel);
}

function resetFilters() {
  state.query = '';
  state.brand = 'all';
  state.sizes.clear();
  dom.search.value = '';
  dom.searchClear.hidden = true;
  renderControls();
  apply();
}

function selectBrand(brandId) {
  state.brand = brandId;
  renderControls();
  apply();
  dom.filters.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function toggleSize(size) {
  if (state.sizes.has(size)) state.sizes.delete(size);
  else state.sizes.add(size);
  renderControls();
  apply();
}

function renderControls() {
  renderBrandTabs(dom.brandTabs, catalog.brands, state.brand, catalog.products.length, selectBrand);
  renderSizeFilters(dom.sizeFilters, catalog.sizes || [], state.sizes, toggleSize);
}

/* ==========================================================================
   Arranque
   ========================================================================== */

async function init() {
  viewer = new Viewer(document.getElementById('modal'));
  renderSkeletons(dom.results, 12);
  readStateFromUrl();

  try {
    catalog = await loadCatalog();
  } catch (error) {
    dom.results.replaceChildren();
    dom.results.setAttribute('aria-busy', 'false');
    dom.resultCount.textContent = 'Catálogo no disponible';
    dom.errorText.textContent = error.message;
    dom.errorState.hidden = false;
    return;
  }

  // Refleja en los controles el estado leído de la URL.
  dom.search.value = state.query;
  dom.searchClear.hidden = !state.query;
  dom.sortSelect.value = state.sort;
  document.querySelectorAll('.viewswitch__btn').forEach((node) => {
    const active = node.dataset.view === state.view;
    node.classList.toggle('is-active', active);
    node.setAttribute('aria-pressed', String(active));
  });
  document.querySelectorAll('[data-size-match]').forEach((node) => {
    const active = node.dataset.sizeMatch === state.sizeMatch;
    node.classList.toggle('is-active', active);
    node.setAttribute('aria-pressed', String(active));
  });

  renderControls();
  bindEvents();
  apply({ syncUrl: false });

  const generated = catalog.generated_at
    ? new Date(catalog.generated_at).toLocaleDateString('es-ES', { day: 'numeric', month: 'long', year: 'numeric' })
    : null;
  const parts = [
    `${catalog.stats.products} colorways`,
    `${catalog.stats.models} modelos`,
    `${catalog.stats.brands} marcas`,
    `${catalog.stats.images} fotografías`,
    `${catalog.stats.stores} tiendas de origen`,
    catalog.sizes?.length
      ? `tallas ${formatSize(catalog.sizes[0])}–${formatSize(catalog.sizes[catalog.sizes.length - 1])}`
      : null,
    generated ? `datos del ${generated}` : null,
    catalog.demo ? 'conjunto de DEMOSTRACIÓN' : null,
  ].filter(Boolean);
  dom.footerMeta.textContent = parts.join(' · ');
}

init();
