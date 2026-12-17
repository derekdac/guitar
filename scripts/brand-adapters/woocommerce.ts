import type { PickguardCatalogItem } from '../../src/types/guitar';
import type { BrandAdapter } from './types';
import {
  cleanTitle,
  inferCompatibleModels,
  inferMaterial,
  isValidStratTelePickguard,
  slugify,
} from './classifier';

interface WooProduct {
  id: number;
  name: string;
  permalink: string;
  prices?: {
    price?: string;
    currency_minor_unit?: number;
  };
  images?: Array<{ src?: string; thumbnail?: string }>;
  categories?: Array<{ name?: string; slug?: string }>;
  tags?: Array<{ name?: string; slug?: string }>;
}

export interface WooCommerceAdapterOptions {
  brandName: string;
  brandSlug?: string;
  baseUrl: string;
  search?: string;
  titleFilter?: RegExp;
  maxPages?: number;
}

export function createWooCommerceAdapter(opts: WooCommerceAdapterOptions): BrandAdapter {
  const brandSlug = opts.brandSlug ?? slugify(opts.brandName);
  const base = opts.baseUrl.replace(/\/$/, '');
  const maxPages = opts.maxPages ?? 10;

  return {
    brandName: opts.brandName,
    brandSlug,
    sourceLabel: base,
    async fetchItems(): Promise<PickguardCatalogItem[]> {
      const seenIds = new Set<number>();
      const items: PickguardCatalogItem[] = [];

      for (let page = 1; page <= maxPages; page++) {
        const params = new URLSearchParams({
          per_page: '100',
          page: String(page),
        });
        if (opts.search) params.set('search', opts.search);

        const endpoint = `${base}/wp-json/wc/store/v1/products?${params.toString()}`;
        const res = await fetch(endpoint, {
          headers: {
            'User-Agent':
              'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
          },
        });

        if (!res.ok) {
          if (page === 1) {
            throw new Error(`${opts.brandName} (${endpoint}) returned HTTP ${res.status}`);
          }
          break;
        }

        const products = (await res.json()) as WooProduct[];
        if (!Array.isArray(products) || products.length === 0) break;

        for (const p of products) {
          if (seenIds.has(p.id)) continue;
          seenIds.add(p.id);

          const title = cleanTitle(p.name ?? '');
          if (opts.titleFilter && !opts.titleFilter.test(title)) continue;
          if (!isValidStratTelePickguard(title, { requirePickguardWord: true })) continue;

          const tags = [
            ...(p.categories ?? []).map((c) => c.name ?? ''),
            ...(p.tags ?? []).map((t) => t.name ?? ''),
          ].filter(Boolean);

          const compatibleModels = inferCompatibleModels(title, tags);
          const image = p.images?.[0]?.src || p.images?.[0]?.thumbnail;
          if (compatibleModels.length === 0 || !image || !p.permalink) continue;

          let formattedPrice: string | undefined;
          if (p.prices?.price) {
            const minor = p.prices.currency_minor_unit ?? 2;
            const val = Number(p.prices.price) / Math.pow(10, minor);
            if (Number.isFinite(val) && val > 0) {
              formattedPrice = `$${val.toFixed(2)}`;
            }
          }

          items.push({
            id: `${brandSlug}-wc-${p.id}`,
            brand: opts.brandName,
            name: title,
            compatibleModels,
            material: inferMaterial(title, tags),
            imageUrl: image,
            productUrl: p.permalink,
            price: formattedPrice,
            renderMode: 'masked-photo',
            transform: { scale: 1.05, offsetX: 0, offsetY: 0 },
          });
        }

        if (products.length < 100) break;
      }

      return items;
    },
  };
}
