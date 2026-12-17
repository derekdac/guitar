import fs from 'node:fs/promises';
import path from 'node:path';
import type { PickguardCatalogItem } from '../src/types/guitar';
import { createShopifyAdapter } from './brand-adapters/shopify';
import { createWooCommerceAdapter } from './brand-adapters/woocommerce';
import { extractFenderPartNumber, slugify } from './brand-adapters/classifier';
import type { BrandAdapter } from './brand-adapters/types';

const CATALOG_PATH = path.resolve(process.cwd(), 'public/data/pickguards.json');
const CACHE_DIR = path.resolve(process.cwd(), 'public/pickguards');

const ADAPTERS: BrandAdapter[] = [
  // 1. Carmedon — full Strat & Tele catalog (including all McFly & psychedelic designs)
  createShopifyAdapter({
    brandName: 'Carmedon',
    brandSlug: 'carmedon',
    baseUrl: 'https://carmedon.com',
  }),

  // 2. Genuine Fender OEM pickguards via accessible authorized Fender parts dealers
  //    (fender.com itself is gated behind a Cloudflare anti-bot challenge, HTTP 403)
  createShopifyAdapter({
    brandName: 'Fender',
    brandSlug: 'fender',
    baseUrl: 'https://www.guitaraudio.com',
    collections: ['pickguards', 'guitar-pickguards'],
    vendorOrTitleFilter: /\bfender\b/i,
  }),
  createWooCommerceAdapter({
    brandName: 'Fender',
    brandSlug: 'fender',
    baseUrl: 'https://darrenriley.com',
    search: 'pickguard',
    titleFilter: /\bfender\b/i,
  }),
  createShopifyAdapter({
    brandName: 'Fender',
    brandSlug: 'fender',
    baseUrl: 'https://www.sporthitech.com',
    collections: ['pickguards'],
    vendorOrTitleFilter: /\bfender\b/i,
  }),

  // 3. Decoboom — full custom engraved & painted Strat/Tele pickguard catalog
  createShopifyAdapter({
    brandName: 'Decoboom',
    brandSlug: 'decoboom',
    baseUrl: 'https://decoboom.com',
  }),

  // 4. Quick Guards — custom vintage, anodized aluminum, carbon fiber, bakelite & celluloid Strat/Tele guards
  createShopifyAdapter({
    brandName: 'Quick Guards',
    brandSlug: 'quick-guards',
    baseUrl: 'https://quickguards.com',
    collections: ['fender-stratocaster', 'fender-telecaster'],
  }),

  // 5. Axetreme Creations — custom printed art-series Strat/Tele pickguards
  createWooCommerceAdapter({
    brandName: 'Axetreme Creations',
    brandSlug: 'axetreme-creations',
    baseUrl: 'https://www.axetremecreations.com',
  }),

  // 6. Allparts — aftermarket Strat/Tele pickguards
  createShopifyAdapter({
    brandName: 'Allparts',
    brandSlug: 'allparts',
    baseUrl: 'https://www.allparts.com',
    collections: ['pickguards'],
  }),
];

function detectImageExt(buf: Buffer): '.jpg' | '.png' | '.webp' | null {
  if (buf.length < 2000) return null;
  // JPEG: FF D8 FF
  if (buf[0] === 0xff && buf[1] === 0xd8 && buf[2] === 0xff) return '.jpg';
  // PNG: 89 50 4E 47
  if (buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4e && buf[3] === 0x47) return '.png';
  // WebP: RIFF....WEBP
  if (
    buf.subarray(0, 4).toString('ascii') === 'RIFF' &&
    buf.subarray(8, 12).toString('ascii') === 'WEBP'
  ) {
    return '.webp';
  }
  return null;
}

async function downloadAndValidateImage(
  url: string,
  brandSlug: string,
  id: string
): Promise<string | null> {
  if (!url.startsWith('http')) return null;

  const brandDir = path.join(CACHE_DIR, brandSlug);
  await fs.mkdir(brandDir, { recursive: true });

  // Check if already cached on disk
  for (const ext of ['.jpg', '.png', '.webp'] as const) {
    const existing = path.join(brandDir, `${id}${ext}`);
    try {
      const stat = await fs.stat(existing);
      if (stat.size >= 2000) {
        return `/pickguards/${brandSlug}/${id}${ext}`;
      }
    } catch {
      // not cached yet
    }
  }

  for (let attempt = 1; attempt <= 2; attempt++) {
    try {
      const ctrl = new AbortController();
      const timeout = setTimeout(() => ctrl.abort(), 15000);
      const res = await fetch(url, {
        signal: ctrl.signal,
        headers: {
          'User-Agent':
            'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
        },
      });
      clearTimeout(timeout);
      if (!res.ok) continue;

      const buf = Buffer.from(await res.arrayBuffer());
      const ext = detectImageExt(buf);
      if (!ext) return null;

      const outPath = path.join(brandDir, `${id}${ext}`);
      await fs.writeFile(outPath, buf);
      return `/pickguards/${brandSlug}/${id}${ext}`;
    } catch {
      if (attempt === 2) return null;
    }
  }
  return null;
}

async function mapWithConcurrency<T, R>(
  items: T[],
  limit: number,
  fn: (item: T) => Promise<R>
): Promise<R[]> {
  const results: R[] = new Array(items.length);
  let idx = 0;

  async function worker() {
    while (true) {
      const current = idx++;
      if (current >= items.length) return;
      results[current] = await fn(items[current]);
    }
  }

  const workers = Array.from({ length: Math.min(limit, items.length) }, () => worker());
  await Promise.all(workers);
  return results;
}

function dedupeItems(items: PickguardCatalogItem[]): PickguardCatalogItem[] {
  const byId = new Map<string, PickguardCatalogItem>();
  const seenFenderParts = new Set<string>();
  const seenBrandTitle = new Set<string>();

  for (const item of items) {
    if (byId.has(item.id)) continue;

    if (item.brand === 'Fender') {
      const partNo = extractFenderPartNumber(item.name);
      if (partNo) {
        if (seenFenderParts.has(partNo)) continue;
        seenFenderParts.add(partNo);
      }
    }

    const normKey = `${item.brand.toLowerCase()}::${slugify(item.name)}`;
    if (seenBrandTitle.has(normKey)) continue;
    seenBrandTitle.add(normKey);

    byId.set(item.id, item);
  }

  return Array.from(byId.values());
}

async function removeOldRootLevelFiles() {
  try {
    const entries = await fs.readdir(CACHE_DIR, { withFileTypes: true });
    for (const entry of entries) {
      if (entry.isFile()) {
        await fs.unlink(path.join(CACHE_DIR, entry.name));
      }
    }
  } catch {
    // ignore
  }
}

async function main() {
  await fs.mkdir(CACHE_DIR, { recursive: true });
  await removeOldRootLevelFiles();

  const fetched: Array<{ item: PickguardCatalogItem; brandSlug: string }> = [];

  for (const adapter of ADAPTERS) {
    try {
      console.log(`Indexing ${adapter.brandName} (${adapter.sourceLabel})...`);
      const items = await adapter.fetchItems();
      console.log(`  -> Found ${items.length} Strat/Tele pickguards from ${adapter.sourceLabel}`);
      for (const item of items) {
        fetched.push({ item, brandSlug: adapter.brandSlug });
      }
    } catch (err) {
      console.warn(
        `  -> Skipped ${adapter.brandName} (${adapter.sourceLabel}): ${(err as Error).message}`
      );
    }
  }

  const deduped = dedupeItems(fetched.map((f) => f.item));
  const brandSlugById = new Map(fetched.map((f) => [f.item.id, f.brandSlug]));

  console.log(`\nDownloading & validating ${deduped.length} product photos (12x concurrent)...`);
  let failedImages = 0;

  const withLocalImages = await mapWithConcurrency(deduped, 12, async (item) => {
    const brandSlug = brandSlugById.get(item.id) ?? slugify(item.brand);
    const localUrl = await downloadAndValidateImage(item.imageUrl, brandSlug, item.id);
    if (!localUrl) {
      failedImages++;
      return null;
    }
    return { ...item, imageUrl: localUrl };
  });

  const validItems = withLocalImages.filter((x): x is PickguardCatalogItem => x !== null);

  // Sort by curated brand order, keeping McFly prominent within Carmedon
  const BRAND_ORDER: Record<string, number> = {
    Carmedon: 1,
    Fender: 2,
    Decoboom: 3,
    'Quick Guards': 4,
    'Axetreme Creations': 5,
    Allparts: 6,
  };

  validItems.sort((a, b) => {
    const ba = BRAND_ORDER[a.brand] ?? 99;
    const bb = BRAND_ORDER[b.brand] ?? 99;
    if (ba !== bb) return ba - bb;
    const aMcFly = /mcfly/i.test(a.name) ? 0 : 1;
    const bMcFly = /mcfly/i.test(b.name) ? 0 : 1;
    if (aMcFly !== bMcFly) return aMcFly - bMcFly;
    return a.name.localeCompare(b.name);
  });

  await fs.writeFile(CATALOG_PATH, JSON.stringify(validItems, null, 2) + '\n');

  // Print summary by brand
  const counts = new Map<string, { total: number; strat: number; tele: number }>();
  for (const item of validItems) {
    const entry = counts.get(item.brand) ?? { total: 0, strat: 0, tele: 0 };
    entry.total++;
    if (item.compatibleModels.some((m) => m.startsWith('strat-'))) entry.strat++;
    if (item.compatibleModels.some((m) => m.startsWith('tele-'))) entry.tele++;
    counts.set(item.brand, entry);
  }

  console.log(`\n=== Catalog Summary (${validItems.length} pickguards, ${failedImages} skipped images) ===`);
  for (const [brand, c] of counts.entries()) {
    console.log(`  ${brand.padEnd(20)} total=${c.total} (Strat=${c.strat}, Tele=${c.tele})`);
  }
  const mcflyCount = validItems.filter((i) => /mcfly/i.test(i.name)).length;
  console.log(`  Carmedon McFly items: ${mcflyCount}`);
  console.log(`Wrote ${validItems.length} pickguards to ${CATALOG_PATH}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
