import { useState, useEffect, useCallback } from 'react';
import type {
  BodyModel,
  FretboardMaterial,
  GuitarConfig,
  HardwareFinish,
  PickguardCatalogItem,
} from '../types/guitar';

export function isPickguardCompatible(
  pickguard: PickguardCatalogItem | undefined,
  model: BodyModel
): boolean {
  return Boolean(pickguard && pickguard.compatibleModels.includes(model));
}

export function resolveCompatiblePickguard(
  catalog: PickguardCatalogItem[],
  model: BodyModel,
  pickguardId: string
): PickguardCatalogItem | undefined {
  if (pickguardId === 'custom-url') return undefined;
  const exact = catalog.find((p) => p.id === pickguardId);
  if (isPickguardCompatible(exact, model)) {
    return exact;
  }
  return catalog.find((p) => p.compatibleModels.includes(model));
}

export const VALID_MODELS: BodyModel[] = [
  'strat-sss',
  'strat-hss',
  'strat-hh',
  'tele-ss',
  'tele-deluxe',
  'tele-thinline',
];

export const VALID_FRETBOARDS: FretboardMaterial[] = [
  'maple',
  'roasted-maple',
  'rosewood',
  'ebony',
];

export const VALID_HARDWARE: HardwareFinish[] = ['chrome', 'gold', 'black'];

export const DEFAULT_CONFIG: GuitarConfig = {
  model: 'strat-sss',
  bodyFinish: '3t-sunburst',
  fretboard: 'rosewood',
  pickupCoverColor: '#F5F2E6',
  knobColor: '#F5F2E6',
  switchTipColor: '#F5F2E6',
  hardwareFinish: 'chrome',
  pickguardId: 'carmedon-6891555782812',
  customPickguardUrl: '',
  customScale: 1,
  customOffsetX: 0,
  customOffsetY: 0,
};

export function parseConfigFromSearch(search: string): GuitarConfig {
  const params = new URLSearchParams(search);
  const modelParam = params.get('m') as BodyModel | null;
  const fretParam = params.get('fb') as FretboardMaterial | null;
  const hwParam = params.get('hw') as HardwareFinish | null;

  const scale = Number(params.get('cs'));
  const offsetX = Number(params.get('cx'));
  const offsetY = Number(params.get('cy'));

  return {
    model: modelParam && VALID_MODELS.includes(modelParam) ? modelParam : DEFAULT_CONFIG.model,
    bodyFinish: params.get('bf') || DEFAULT_CONFIG.bodyFinish,
    fretboard: fretParam && VALID_FRETBOARDS.includes(fretParam) ? fretParam : DEFAULT_CONFIG.fretboard,
    pickupCoverColor: params.get('pc') || DEFAULT_CONFIG.pickupCoverColor,
    knobColor: params.get('kc') || DEFAULT_CONFIG.knobColor,
    switchTipColor: params.get('st') || DEFAULT_CONFIG.switchTipColor,
    hardwareFinish: hwParam && VALID_HARDWARE.includes(hwParam) ? hwParam : DEFAULT_CONFIG.hardwareFinish,
    pickguardId: params.get('pg') || DEFAULT_CONFIG.pickguardId,
    customPickguardUrl: params.get('cu') || '',
    customScale: Number.isFinite(scale) && scale >= 0.3 && scale <= 3 ? scale : 1,
    customOffsetX: Number.isFinite(offsetX) ? offsetX : 0,
    customOffsetY: Number.isFinite(offsetY) ? offsetY : 0,
  };
}

export function serializeConfigToSearch(config: GuitarConfig): string {
  const params = new URLSearchParams();
  params.set('m', config.model);
  params.set('bf', config.bodyFinish);
  params.set('fb', config.fretboard);
  params.set('pc', config.pickupCoverColor);
  params.set('kc', config.knobColor);
  params.set('st', config.switchTipColor);
  params.set('hw', config.hardwareFinish);
  params.set('pg', config.pickguardId);
  if (config.pickguardId === 'custom-url' && config.customPickguardUrl) {
    params.set('cu', config.customPickguardUrl);
    if (config.customScale !== 1) params.set('cs', config.customScale.toFixed(2));
    if (config.customOffsetX !== 0) params.set('cx', String(config.customOffsetX));
    if (config.customOffsetY !== 0) params.set('cy', String(config.customOffsetY));
  }
  return `?${params.toString()}`;
}

export function useGuitarConfig() {
  const [config, setConfig] = useState<GuitarConfig>(() =>
    typeof window !== 'undefined' ? parseConfigFromSearch(window.location.search) : DEFAULT_CONFIG
  );

  useEffect(() => {
    const query = serializeConfigToSearch(config);
    if (window.location.search !== query) {
      window.history.replaceState(null, '', `${window.location.pathname}${query}`);
    }
  }, [config]);

  const updateConfig = useCallback((patch: Partial<GuitarConfig>) => {
    setConfig((prev) => ({ ...prev, ...patch }));
  }, []);

  const resetConfig = useCallback(() => {
    setConfig(DEFAULT_CONFIG);
  }, []);

  return { config, updateConfig, resetConfig };
}
