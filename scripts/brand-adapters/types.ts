import type { PickguardCatalogItem } from '../../src/types/guitar';

export interface BrandAdapter {
  brandName: string;
  brandSlug: string;
  sourceLabel: string;
  fetchItems: () => Promise<PickguardCatalogItem[]>;
}
