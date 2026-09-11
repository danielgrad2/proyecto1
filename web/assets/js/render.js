/**
 * render.js — construcción del DOM.
 *
 * Todo se crea con `document.createElement` (nada de innerHTML con datos del
 * catálogo) para evitar inyección de HTML desde los títulos scrapeados.
 *
 * Rendimiento:
 *   - `loading="lazy"` + `decoding="async"` en todas las imágenes.
 *   - Las tarjetas se revelan con IntersectionObserver (fade + translate),
 *     no con listeners de scroll.
 *   - El pintado se hace por lotes sobre un DocumentFragment.
 */

import { formatSize, formatSizeRange } from './catalog.js';

/** Observador único que añade `.is-in` cuando la tarjeta entra en pantalla. */
const revealObserver = new IntersectionObserver((entries, observer) => {
  entries.forEach((entry) => {
    if (!entry.isIntersecting) return;
    entry.target.classList.add('is-in');
    observer.unobserve(entry.target);
  });
}, { rootMargin: '120px 0px' });

export function observeReveal(element) {
  revealObserver.observe(element);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

/**
 * Crea la imagen de una ficha.
 *
 * Si la foto no carga (por ejemplo si el catálogo se generó con URLs directas
 * de Yupoo y el CDN devuelve 403 por hotlink), la tarjeta no queda rota: se
 * marca el contenedor y se muestra el nombre del modelo como sustituto.
 */
function createShot(product, { ratio = null, eager = false } = {}) {
  const figure = el('figure', 'shot');
  if (ratio) figure.style.aspectRatio = ratio;
  figure.dataset.label = `${product.model}${product.colorway && product.colorway !== 'Original' ? ` · ${product.colorway}` : ''}`;

  const img = el('img');
  img.src = product.cover;
  img.alt = product.title;
  img.loading = eager ? 'eager' : 'lazy';
  img.decoding = 'async';
  img.classList.add('is-loading');
  img.addEventListener('load', () => img.classList.remove('is-loading'), { once: true });
  img.addEventListener('error', () => {
    figure.classList.add('is-broken');
    img.remove();
  }, { once: true });

  figure.append(img);
  return figure;
}

function createSizeChip(size, { interactive = false, active = false } = {}) {
  const chip = el(interactive ? 'button' : 'span', 'sizechip', formatSize(size));
  if (interactive) {
    chip.type = 'button';
    chip.dataset.size = String(size);
    chip.setAttribute('aria-pressed', String(active));
    chip.classList.toggle('is-active', active);
  }
  return chip;
}

/* ==========================================================================
   Tarjeta de colorway (vista plana)
   ========================================================================== */

export function createColorwayCard(product, onOpen) {
  const card = el('button', 'card');
  card.type = 'button';
  card.style.setProperty('--card-accent', product.accent);
  card.setAttribute('aria-label', `Ver ${product.title} ampliado`);

  const body = el('div', 'card__body');
  body.append(
    el('span', 'card__brand', product.brand),
    el('h3', 'card__model', product.model),
    el('p', 'card__colorway', product.colorway),
  );

  const foot = el('div', 'card__foot');
  foot.append(el('span', null, formatSizeRange(product.sizes)));
  if (product.images.length > 1) {
    foot.append(el('span', null, `${product.images.length} fotos`));
  }
  body.append(foot);

  card.append(createShot(product), body);
  card.addEventListener('click', () => onOpen(product, 0));
  observeReveal(card);
  return card;
}

/* ==========================================================================
   Tarjeta de modelo (vista agrupada: Marca > Modelo > Colorways)
   ========================================================================== */

const MAX_SWATCHES = 6;

export function createModelCard(group, onOpen) {
  const card = el('article', 'model-card');
  card.style.setProperty('--card-accent', group.accent);

  let current = group.colorways[0];
  const shot = createShot(current, { ratio: '4 / 3' });
  shot.setAttribute('role', 'button');
  shot.tabIndex = 0;
  shot.setAttribute('aria-label', `Ver ${current.title} ampliado`);

  const openCurrent = () => onOpen(current, 0);
  shot.addEventListener('click', openCurrent);
  shot.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      openCurrent();
    }
  });

  const body = el('div', 'model-card__body');
  const head = el('div', 'model-card__head');
  head.append(el('h3', 'model-card__name', group.model));
  body.append(el('span', 'card__brand', group.brand), head);

  const colorwayLabel = group.colorways.length === 1 ? '1 colorway' : `${group.colorways.length} colorways`;
  const meta = el('p', 'model-card__meta', `${colorwayLabel} · ${formatSizeRange(group.sizes)}`);
  body.append(meta);

  // Un modelo con un solo colorway no necesita tira de miniaturas.
  if (group.colorways.length < 2) {
    card.append(shot, body);
    observeReveal(card);
    return card;
  }

  // Miniaturas de colorway: al pasar el ratón cambian la foto principal,
  // al pulsar abren el visor con ese colorway concreto.
  const swatches = el('div', 'swatches');
  const visible = group.colorways.slice(0, MAX_SWATCHES);

  visible.forEach((colorway, index) => {
    const swatch = el('button', 'swatch');
    swatch.type = 'button';
    swatch.title = colorway.colorway;
    swatch.setAttribute('aria-label', `Ver ${colorway.title}`);
    swatch.classList.toggle('is-active', index === 0);

    const thumb = el('img');
    thumb.src = colorway.cover;
    thumb.alt = colorway.colorway;
    thumb.loading = 'lazy';
    thumb.decoding = 'async';
    thumb.addEventListener('error', () => { thumb.style.visibility = 'hidden'; }, { once: true });
    swatch.append(thumb);

    const activate = () => {
      current = colorway;
      const main = shot.querySelector('img');
      if (main) {
        main.src = colorway.cover;
        main.alt = colorway.title;
      }
      shot.dataset.label = `${colorway.model} · ${colorway.colorway}`;
      shot.setAttribute('aria-label', `Ver ${colorway.title} ampliado`);
      meta.textContent = `${colorway.colorway} · ${formatSizeRange(colorway.sizes)}`;
      swatches.querySelectorAll('.swatch').forEach((node) => node.classList.remove('is-active'));
      swatch.classList.add('is-active');
    };

    swatch.addEventListener('mouseenter', activate);
    swatch.addEventListener('focus', activate);
    swatch.addEventListener('click', () => {
      activate();
      onOpen(colorway, 0);
    });
    swatches.append(swatch);
  });

  if (group.colorways.length > MAX_SWATCHES) {
    const more = el('button', 'swatch swatch--more', `+${group.colorways.length - MAX_SWATCHES}`);
    more.type = 'button';
    more.title = 'Ver el resto de colorways de este modelo';
    more.addEventListener('click', () => onOpen(group.colorways[MAX_SWATCHES], 0));
    swatches.append(more);
  }

  body.append(swatches);
  card.append(shot, body);
  observeReveal(card);
  return card;
}

/* ==========================================================================
   Controles
   ========================================================================== */

export function renderBrandTabs(container, brands, activeBrand, total, onSelect) {
  container.replaceChildren();

  const makeTab = (id, name, count, accent) => {
    const tab = el('button', 'brandtab');
    tab.type = 'button';
    tab.dataset.brand = id;
    tab.style.setProperty('--tab-accent', accent);
    tab.classList.toggle('is-active', id === activeBrand);
    tab.setAttribute('aria-pressed', String(id === activeBrand));
    tab.append(el('span', 'brandtab__dot'), el('span', null, name), el('span', 'brandtab__count', String(count)));
    tab.addEventListener('click', () => onSelect(id));
    return tab;
  };

  container.append(makeTab('all', 'Todas', total, '#f4f4f7'));
  brands.forEach((brand) => {
    container.append(makeTab(brand.id, brand.name, brand.count, brand.accent));
  });
}

export function renderSizeFilters(container, sizes, selected, onToggle) {
  container.replaceChildren();
  sizes.forEach((size) => {
    const chip = createSizeChip(size, { interactive: true, active: selected.has(size) });
    chip.addEventListener('click', () => onToggle(size));
    container.append(chip);
  });
}

export function renderSizeList(container, sizes) {
  container.replaceChildren();
  if (!sizes.length) {
    container.append(el('span', 'sizechip', 'Sin tallas detectadas'));
    return;
  }
  sizes.forEach((size) => container.append(createSizeChip(size)));
}

export function renderStats(container, stats) {
  container.replaceChildren();
  stats.forEach(([label, value]) => {
    const block = el('div');
    block.append(el('dt', null, label), el('dd', null, value));
    container.append(block);
  });
}

export function renderSkeletons(container, count = 12) {
  container.replaceChildren();
  const fragment = document.createDocumentFragment();
  for (let index = 0; index < count; index += 1) {
    fragment.append(el('div', 'skeleton'));
  }
  container.append(fragment);
}

/** Pinta un lote de elementos en un solo reflow. */
export function appendChunk(container, items, factory) {
  const fragment = document.createDocumentFragment();
  items.forEach((item) => fragment.append(factory(item)));
  container.append(fragment);
}
