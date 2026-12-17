import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  DEFAULT_CONFIG,
  isPickguardCompatible,
  parseConfigFromSearch,
  resolveCompatiblePickguard,
  serializeConfigToSearch,
  VALID_FRETBOARDS,
  VALID_HARDWARE,
  VALID_MODELS,
} from './useGuitarConfig';
import { BODY_FINISHES, PLASTIC_COLOR_SWATCHES } from '../data/presets';
import type {
  BodyCatalogItem,
  PickguardCatalogItem,
  StageLayersManifest,
} from '../types/guitar';

describe('URL state serialization', () => {
  it('round-trips all 6 guitar models and hardware colors', () => {
    for (const model of VALID_MODELS) {
      const cfg = {
        ...DEFAULT_CONFIG,
        model,
        bodyFinish: 'surf-green',
        fretboard: 'roasted-maple' as const,
        pickupCoverColor: '#1E1F22',
        knobColor: '#D8B35B',
        switchTipColor: '#D4E2D4',
        hardwareFinish: 'gold' as const,
        pickguardId: 'fender-anodized-gold',
      };
      const search = serializeConfigToSearch(cfg);
      const parsed = parseConfigFromSearch(search);
      expect(parsed).toEqual(cfg);
    }
  });

  it('round-trips custom pickguard URL and alignment parameters', () => {
    const cfg = {
      ...DEFAULT_CONFIG,
      pickguardId: 'custom-url',
      customPickguardUrl: 'https://example.com/guard.png',
      customScale: 1.35,
      customOffsetX: -12,
      customOffsetY: 18,
    };
    const parsed = parseConfigFromSearch(serializeConfigToSearch(cfg));
    expect(parsed).toEqual(cfg);
  });

  it('falls back safely on invalid query parameters', () => {
    const parsed = parseConfigFromSearch('?m=invalid-model&fb=plastic&hw=brass&cs=99');
    expect(parsed.model).toBe(DEFAULT_CONFIG.model);
    expect(parsed.fretboard).toBe(DEFAULT_CONFIG.fretboard);
    expect(parsed.hardwareFinish).toBe(DEFAULT_CONFIG.hardwareFinish);
    expect(parsed.customScale).toBe(1);
  });
});

describe('Pickguard catalog integrity', () => {
  it('contains valid PickguardCatalogItem entries with verified local photos and buy links', () => {
    const raw = fs.readFileSync(
      path.resolve(process.cwd(), 'public/data/pickguards.json'),
      'utf-8'
    );
    const items = JSON.parse(raw) as PickguardCatalogItem[];
    expect(items.length).toBeGreaterThanOrEqual(500);

    const brands = new Set<string>();
    let mcflyCount = 0;

    for (const item of items) {
      expect(item.id).toBeTruthy();
      expect(item.brand).toBeTruthy();
      expect(item.name).toBeTruthy();
      expect(item.compatibleModels.length).toBeGreaterThan(0);
      expect(item.productUrl.startsWith('http')).toBe(true);
      expect(item.imageUrl.startsWith('/pickguards/')).toBe(true);
      expect(item.renderMode).toBe('masked-photo');

      const imgPath = path.resolve(process.cwd(), 'public', item.imageUrl.slice(1));
      const stat = fs.statSync(imgPath);
      expect(stat.size).toBeGreaterThan(0);

      expect(item.overlayImageUrl?.startsWith('/pickguards-overlay/')).toBe(true);
      const overlayPath = path.resolve(
        process.cwd(),
        'public',
        item.overlayImageUrl!.slice(1)
      );
      const overlayStat = fs.statSync(overlayPath);
      expect(overlayStat.size).toBeGreaterThan(0);

      brands.add(item.brand);
      if (item.brand === 'Carmedon' && item.name.toLowerCase().includes('mcfly')) {
        mcflyCount++;
      }
    }

    expect(items.length).toBe(617);
    expect(brands.has('Carmedon')).toBe(true);
    expect(brands.has('Fender')).toBe(true);
    expect(brands.size).toBeGreaterThanOrEqual(4);
    expect(mcflyCount).toBeGreaterThan(0);

    // Strict QC invariants: zero left-handed listings, zero mismatched layouts, every model covered
    for (const item of items) {
      expect(/\bleft[\s-]*hand|\blefty\b/i.test(item.name)).toBe(false);
      expect(/h[\s/-]*s[\s/-]*h/i.test(item.name)).toBe(false);
      if (/\b2\s*humbucker\b|\b1hb\/2sc\b|\b1hb\s*2sc\b/i.test(item.name)) {
        expect(item.compatibleModels).not.toContain('strat-sss');
      }
      if (item.brand === 'Carmedon' && item.compatibleModels.includes('strat-sss')) {
        expect(item.compatibleModels).not.toContain('strat-hh');
      }
    }

    for (const model of VALID_MODELS) {
      const compatible = items.filter((p) => p.compatibleModels.includes(model));
      expect(compatible.length).toBeGreaterThanOrEqual(2);
    }

    // Render-time compatibility fallback helper
    const teleSsGuard = items.find((p) => p.compatibleModels.includes('tele-ss') && !p.compatibleModels.includes('tele-deluxe'))!;
    expect(isPickguardCompatible(teleSsGuard, 'tele-ss')).toBe(true);
    expect(isPickguardCompatible(teleSsGuard, 'tele-deluxe')).toBe(false);
    const resolved = resolveCompatiblePickguard(items, 'tele-deluxe', teleSsGuard.id);
    expect(resolved).toBeDefined();
    expect(resolved!.compatibleModels).toContain('tele-deluxe');
  });
});

describe('Stage layer manifest integrity', () => {
  it('provides verified pixel-aligned static layers for all 6 models and every finish/hardware option', () => {
    const raw = fs.readFileSync(
      path.resolve(process.cwd(), 'public/data/stage-layers.json'),
      'utf-8'
    );
    const manifest = JSON.parse(raw) as StageLayersManifest;
    expect(manifest.stageWidth).toBe(756);
    expect(manifest.stageHeight).toBe(1344);

    const assertAssetExists = (relUrl: string) => {
      expect(relUrl.startsWith('/')).toBe(true);
      const fullPath = path.resolve(process.cwd(), 'public', relUrl.slice(1));
      const stat = fs.statSync(fullPath);
      expect(stat.size).toBeGreaterThan(0);
    };

    for (const model of VALID_MODELS) {
      const m = manifest.models[model];
      expect(m).toBeDefined();
      expect(m.width).toBe(756);
      expect(m.height).toBe(1344);
      expect(m.pickguardBox.width).toBeGreaterThan(0);
      expect(m.pickguardBox.height).toBeGreaterThan(0);

      assertAssetExists(m.baseImage);
      assertAssetExists(m.bodyMask);
      assertAssetExists(m.bodyShading);
      assertAssetExists(m.pickguardMask);
      assertAssetExists(m.pickguardShading);
      assertAssetExists(m.stringsTop);

      for (const finish of BODY_FINISHES) {
        assertAssetExists(m.bodyFinishes[finish.id]);
      }
      for (const fb of VALID_FRETBOARDS) {
        assertAssetExists(m.fretboards[fb]);
      }
      for (const hw of VALID_HARDWARE) {
        assertAssetExists(m.hardware[hw]);
      }
      for (const sw of PLASTIC_COLOR_SWATCHES) {
        assertAssetExists(m.pickups[sw.id]);
        assertAssetExists(m.knobs[sw.id]);
        assertAssetExists(m.switch[sw.id]);
      }
    }

    expect(Object.keys(manifest.pickguardTemplates)).toEqual(
      expect.arrayContaining(['strat', 'tele-ss', 'tele-deluxe', 'tele-thinline'])
    );
  });
});

describe('Body finish catalog integrity', () => {
  it('contains Stratocaster and Telecaster studio photos for every body finish', () => {
    const raw = fs.readFileSync(
      path.resolve(process.cwd(), 'public/data/bodies.json'),
      'utf-8'
    );
    const bodies = JSON.parse(raw) as BodyCatalogItem[];
    expect(bodies.length).toBeGreaterThanOrEqual(13);
    expect(bodies.some((b) => b.id === 'buttercream')).toBe(true);
    expect(BODY_FINISHES.some((b) => b.id === 'buttercream')).toBe(true);

    for (const body of bodies) {
      expect(body.id).toBeTruthy();
      expect(body.name).toBeTruthy();
      expect(body.hex.startsWith('#')).toBe(true);
      expect(body.stratImageUrl.startsWith('/bodies/strat/')).toBe(true);
      expect(body.teleImageUrl.startsWith('/bodies/tele/')).toBe(true);

      const stratStat = fs.statSync(
        path.resolve(process.cwd(), 'public', body.stratImageUrl.slice(1))
      );
      const teleStat = fs.statSync(
        path.resolve(process.cwd(), 'public', body.teleImageUrl.slice(1))
      );
      expect(stratStat.size).toBeGreaterThan(0);
      expect(teleStat.size).toBeGreaterThan(0);
    }
  });
});
