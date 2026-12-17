export type BodyModel =
  | 'strat-sss'
  | 'strat-hss'
  | 'strat-hh'
  | 'tele-ss'
  | 'tele-deluxe'
  | 'tele-thinline';

export type FretboardMaterial = 'maple' | 'rosewood' | 'ebony' | 'roasted-maple';

export type HardwareFinish = 'chrome' | 'gold' | 'black';

export interface GuitarConfig {
  model: BodyModel;
  bodyFinish: string;       // Preset ID (e.g. '3t-sunburst') or hex color '#xxxxxx'
  fretboard: FretboardMaterial;
  pickupCoverColor: string; // Hex color
  knobColor: string;        // Hex color
  switchTipColor: string;   // Hex color
  hardwareFinish: HardwareFinish;
  pickguardId: string;      // Catalog ID or 'custom-url'
  customPickguardUrl: string;
  customScale: number;
  customOffsetX: number;
  customOffsetY: number;
}

export interface PickguardCatalogItem {
  id: string;
  brand: string;
  name: string;
  compatibleModels: BodyModel[];
  material: string;
  imageUrl: string;
  overlayImageUrl?: string;
  overlayTemplate?: string;
  productUrl: string;
  price?: string;
  renderMode: 'swatch' | 'masked-photo' | 'procedural';
  proceduralPattern?: 'tortoise' | 'pearloid-white' | 'pearloid-black' | 'mint' | 'parchment' | 'anodized-gold' | 'black-3ply' | 'white-3ply';
  transform?: {
    scale: number;
    offsetX: number;
    offsetY: number;
  };
}

export interface PickguardBox {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface ModelStageLayers {
  model: BodyModel;
  width: number;
  height: number;
  baseImage: string;
  bodyMask: string;
  bodyShading: string;
  pickguardMask: string;
  pickguardShading: string;
  stringsTop: string;
  pickguardBox: PickguardBox;
  bodyFinishes: Record<string, string>;
  fretboards: Record<FretboardMaterial, string>;
  hardware: Record<HardwareFinish, string>;
  pickups: Record<string, string>;
  knobs: Record<string, string>;
  switch: Record<string, string>;
}

export interface StageLayersManifest {
  version: number;
  stageWidth: number;
  stageHeight: number;
  models: Record<BodyModel, ModelStageLayers>;
  pickguardTemplates: Record<string, PickguardBox>;
}

export interface BodyFinishOption {
  id: string;
  name: string;
  type: 'solid' | 'burst';
  primaryColor: string;
  secondaryColor?: string;
  tertiaryColor?: string;
}

export interface BodyCatalogItem {
  id: string;
  name: string;
  type: 'solid' | 'burst';
  hex: string;
  stratImageUrl: string;
  teleImageUrl: string;
  secondaryColor?: string;
  tertiaryColor?: string;
  productUrl?: string;
}

export interface ColorSwatch {
  id: string;
  name: string;
  hex: string;
}

export interface ModelMeta {
  id: BodyModel;
  family: 'strat' | 'tele';
  label: string;
  shortLabel: string;
  description: string;
}
