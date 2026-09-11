/**
 * modal.js — visor ampliado.
 *
 * Muestra la fotografía en alta resolución, las tallas de ESE colorway y la
 * ficha detallada. Navega entre colorways (←/→) y entre fotos del mismo
 * álbum (↑/↓ o miniaturas), con bloqueo de scroll y trampa de foco.
 */

import { formatSizeRange } from './catalog.js';
import { renderSizeList } from './render.js';

const FOCUSABLE = 'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])';

export class Viewer {
  constructor(root) {
    this.root = root;
    this.dialog = root.querySelector('.modal__dialog');
    this.image = root.querySelector('#modalImage');
    this.counter = root.querySelector('#modalCounter');
    this.badge = root.querySelector('#modalBrand');
    this.title = root.querySelector('#modalTitle');
    this.colorway = root.querySelector('#modalColorway');
    this.sizes = root.querySelector('#modalSizes');
    this.sizeCount = root.querySelector('#modalSizeCount');
    this.thumbs = root.querySelector('#modalThumbs');
    this.meta = root.querySelector('#modalMeta');
    this.link = root.querySelector('#modalLink');
    this.prevButton = root.querySelector('#modalPrev');
    this.nextButton = root.querySelector('#modalNext');

    this.items = [];
    this.index = 0;
    this.photoIndex = 0;
    this.lastFocused = null;

    root.querySelectorAll('[data-close]').forEach((node) => {
      node.addEventListener('click', () => this.close());
    });
    this.prevButton.addEventListener('click', () => this.step(-1));
    this.nextButton.addEventListener('click', () => this.step(1));
    document.addEventListener('keydown', (event) => this.onKeydown(event));
  }

  get isOpen() {
    return !this.root.hidden;
  }

  get current() {
    return this.items[this.index];
  }

  /**
   * Abre el visor.
   * @param {Array} items   lista de colorways navegable con las flechas
   * @param {number} index  posición inicial dentro de esa lista
   * @param {number} photoIndex foto inicial del álbum
   */
  open(items, index, photoIndex = 0) {
    this.items = items;
    this.index = Math.max(0, Math.min(index, items.length - 1));
    this.photoIndex = photoIndex;
    this.lastFocused = document.activeElement;

    this.root.hidden = false;
    document.body.classList.add('is-locked');
    this.update();
    this.root.querySelector('.modal__close').focus();
  }

  close() {
    if (!this.isOpen) return;
    this.root.hidden = true;
    document.body.classList.remove('is-locked');
    this.image.removeAttribute('src');
    if (this.lastFocused && typeof this.lastFocused.focus === 'function') {
      this.lastFocused.focus();
    }
  }

  step(delta) {
    if (this.items.length < 2) return;
    this.index = (this.index + delta + this.items.length) % this.items.length;
    this.photoIndex = 0;
    this.update();
  }

  stepPhoto(delta) {
    const photos = this.current?.images || [];
    if (photos.length < 2) return;
    this.photoIndex = (this.photoIndex + delta + photos.length) % photos.length;
    this.update();
  }

  showPhoto(index) {
    this.photoIndex = index;
    this.update();
  }

  update() {
    const product = this.current;
    if (!product) return;

    const photos = product.images.length ? product.images : [product.cover];
    this.photoIndex = Math.min(this.photoIndex, photos.length - 1);

    this.dialog.style.setProperty('--card-accent', product.accent);

    this.image.classList.add('is-loading');
    this.image.alt = product.title;
    this.image.src = photos[this.photoIndex];
    this.image.onload = () => this.image.classList.remove('is-loading');
    this.image.onerror = () => {
      this.image.classList.remove('is-loading');
      this.image.alt = `No se pudo cargar la imagen de ${product.title}`;
    };

    this.badge.textContent = product.brand;
    this.title.textContent = product.model;
    this.colorway.textContent = product.colorway;

    renderSizeList(this.sizes, product.sizes);
    this.sizeCount.textContent = product.sizes.length ? `· ${formatSizeRange(product.sizes)}` : '';

    this.counter.textContent = photos.length > 1
      ? `Foto ${this.photoIndex + 1} de ${photos.length}`
      : 'Foto única';

    this.renderThumbs(photos);
    this.renderMeta(product);

    this.link.href = product.album_url || '#';
    this.link.hidden = !product.album_url;

    const hasSiblings = this.items.length > 1;
    this.prevButton.hidden = !hasSiblings;
    this.nextButton.hidden = !hasSiblings;

    this.preload(photos);
  }

  renderThumbs(photos) {
    this.thumbs.replaceChildren();
    if (photos.length < 2) {
      this.thumbs.closest('.modal__block').hidden = true;
      return;
    }
    this.thumbs.closest('.modal__block').hidden = false;

    photos.forEach((photo, index) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'thumb';
      button.classList.toggle('is-active', index === this.photoIndex);
      button.setAttribute('aria-label', `Ver foto ${index + 1}`);

      const img = document.createElement('img');
      img.src = photo;
      img.alt = '';
      img.loading = 'lazy';
      img.decoding = 'async';
      button.append(img);

      button.addEventListener('click', () => this.showPhoto(index));
      this.thumbs.append(button);
    });
  }

  renderMeta(product) {
    this.meta.replaceChildren();
    const rows = [
      ['Marca', product.brand],
      ['Modelo', product.model],
      ['Colorway', product.colorway],
      ['Tallas', product.sizes.length ? `${product.sizes.length} disponibles` : 'No detectadas'],
    ];
    if (product.sku) rows.push(['Referencia', product.sku]);
    if (product.store_name) rows.push(['Origen', product.store_name]);

    rows.forEach(([label, value]) => {
      const dt = document.createElement('dt');
      dt.textContent = label;
      const dd = document.createElement('dd');
      dd.textContent = value;
      this.meta.append(dt, dd);
    });
  }

  /** Precarga la foto siguiente y el colorway contiguo: la navegación no parpadea. */
  preload(photos) {
    const candidates = [];
    if (photos.length > 1) candidates.push(photos[(this.photoIndex + 1) % photos.length]);
    if (this.items.length > 1) {
      candidates.push(this.items[(this.index + 1) % this.items.length].cover);
      candidates.push(this.items[(this.index - 1 + this.items.length) % this.items.length].cover);
    }
    candidates.filter(Boolean).forEach((src) => { new Image().src = src; });
  }

  onKeydown(event) {
    if (!this.isOpen) return;

    switch (event.key) {
      case 'Escape':
        event.preventDefault();
        this.close();
        break;
      case 'ArrowRight':
        event.preventDefault();
        this.step(1);
        break;
      case 'ArrowLeft':
        event.preventDefault();
        this.step(-1);
        break;
      case 'ArrowDown':
        event.preventDefault();
        this.stepPhoto(1);
        break;
      case 'ArrowUp':
        event.preventDefault();
        this.stepPhoto(-1);
        break;
      case 'Tab':
        this.trapFocus(event);
        break;
      default:
        break;
    }
  }

  /** Mantiene el tabulador dentro del diálogo mientras está abierto. */
  trapFocus(event) {
    const nodes = [...this.dialog.querySelectorAll(FOCUSABLE)].filter(
      (node) => !node.hidden && node.offsetParent !== null,
    );
    if (!nodes.length) return;

    const first = nodes[0];
    const last = nodes[nodes.length - 1];

    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }
}
