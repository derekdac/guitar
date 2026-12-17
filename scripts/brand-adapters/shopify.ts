import type { PickguardCatalogItem } from '../../src/types/guitar';
import type { BrandAdapter } from './types';
import {
  cleanTitle,
  inferCompatibleModels,
  inferMaterial,
  isValidStratTelePickguard,
  slugify,
} from './classifier';

interface ShopifyProduct {
  id: number;
  title: string;
  handle: string;
  vendor?: string;
  product_type?: string;
  tags?: string[] | string;
  images?: Array<{ src: string }>;
  variants?: Array<{ title?: string; price?: string }>;
}

export interface ShopifyAdapterOptions {
  brandName: string;
  brandSlug?: string;
  baseUrl: string;
  collections?: string[];
  /** If set, only include products where vendor or title matches this regex */
  vendorOrTitleFilter?: RegExp;
  /** Require "pickguard" in title (default true; can be false if fetching a dedicated pickguard collection) */
  requirePickguardWord?: boolean;
  maxPages?: number;
}

function normalizeTags(tags?: string[] | string): string[] {
  if (!tags) return [];
  if (Array.isArray(tags)) return tags;
  return tags.split(',').map((t) => t.trim()).filter(Boolean);
}

function toSizedShopifyImage(src: string, width = 600): string {
  if (!src.includes('cdn.shopify.com')) return src;
  const sep = src.includes('?') ? '&' : '?';
  return `${src}${sep}width=${width}`;
}

export function createShopifyAdapter(opts: ShopifyAdapterOptions): BrandAdapter {
  const brandSlug = opts.brandSlug ?? slugify(opts.brandName);
  const base = opts.baseUrl.replace(/\/$/, '');
  const maxPages = opts.maxPages ?? 15;
  const collections = opts.collections && opts.collections.length > 0 ? opts.collections : [null];

  return {
    brandName: opts.brandName,
    brandSlug,
    sourceLabel: base,
    async fetchItems(): Promise<PickguardCatalogItem[]> {
      const seenProductIds = new Set<number>();
      const items: PickguardCatalogItem[] = [];

      for (const coll of collections) {
        for (let page = 1; page <= maxPages; page++) {
          const endpoint = coll
            ? `${base}/collections/${coll}/products.json?limit=250&page=${page}`
            : `${base}/products.json?limit=250&page=${page}`;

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

          const data = (await res.json()) as { products?: ShopifyProduct[] };
          const products = data.products ?? [];
          if (products.length === 0) break;

          for (const p of products) {
            if (seenProductIds.has(p.id)) continue;
            seenProductIds.add(p.id);

            const title = cleanTitle(p.title);
            const vendor = p.vendor ?? '';
            if (opts.vendorOrTitleFilter) {
              if (!opts.vendorOrTitleFilter.test(vendor) && !opts.vendorOrTitleFilter.test(title)) {
                continue;
              }
            }

            if (
              !isValidStratTelePickguard(title, {
                requirePickguardWord: opts.requirePickguardWord ?? true,
              })
            ) {
              continue;
            }

            const tags = normalizeTags(p.tags);
            const variantTitles = (p.variants ?? []).map((v) => v.title ?? '');
            const compatibleModels = inferCompatibleModels(title, tags, variantTitles);
            const rawImage = p.images?.[0]?.src;
            if (compatibleModels.length === 0 || !rawImage) continue;

            const rawPrice = p.variants?.[0]?.price;
            const formattedPrice =
              rawPrice && Number(rawPrice) > 0 ? `$${Number(rawPrice).toFixed(2)}` : undefined;

            items.push({
              id: `${brandSlug}-${p.id}`,
              brand: opts.brandName,
              name: title,
              compatibleModels,
              material: inferMaterial(title, tags),
              imageUrl: toSizedShopifyImage(rawImage, 600),
              productUrl: `${base}/products/${p.handle}`,
              price: formattedPrice,
              renderMode: 'masked-photo',
              transform: { scale: 1.05, offsetX: 0, offsetY: 0 },
            });
          }

          if (products.length < 250) break;
        }
      }

      return items;
    },
  };
}
