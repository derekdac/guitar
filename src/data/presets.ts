import type { BodyFinishOption, ColorSwatch, ModelMeta } from '../types/guitar';

export const MODEL_OPTIONS: ModelMeta[] = [
  {
    id: 'strat-sss',
    family: 'strat',
    label: 'Stratocaster SSS',
    shortLabel: 'Strat SSS',
    description: 'Classic 3 single-coil layout with 11-hole pickguard',
  },
  {
    id: 'strat-hss',
    family: 'strat',
    label: 'Stratocaster HSS',
    shortLabel: 'Strat HSS',
    description: 'Bridge humbucker + 2 single-coils',
  },
  {
    id: 'strat-hh',
    family: 'strat',
    label: 'Stratocaster HH',
    shortLabel: 'Strat HH',
    description: 'Dual humbuckers with 11-hole pickguard',
  },
  {
    id: 'tele-ss',
    family: 'tele',
    label: 'Telecaster SS',
    shortLabel: 'Tele SS',
    description: 'Classic 8-hole pickguard, ashtray bridge & control plate',
  },
  {
    id: 'tele-deluxe',
    family: 'tele',
    label: 'Telecaster Deluxe',
    shortLabel: 'Tele Deluxe',
    description: '72-style large pickguard, dual humbuckers & 4 knobs',
  },
  {
    id: 'tele-thinline',
    family: 'tele',
    label: 'Telecaster Thinline',
    shortLabel: 'Tele Thinline',
    description: 'Semi-hollow f-hole body with sweeping Thinline guard',
  },
];

export const BODY_FINISHES: BodyFinishOption[] = [
  {
    id: '3t-sunburst',
    name: '3-Tone Sunburst',
    type: 'burst',
    primaryColor: '#E59A28',
    secondaryColor: '#9E2A1C',
    tertiaryColor: '#191310',
  },
  {
    id: '2t-sunburst',
    name: '2-Tone Sunburst',
    type: 'burst',
    primaryColor: '#E8A838',
    secondaryColor: '#5B2C16',
    tertiaryColor: '#1C120C',
  },
  {
    id: 'olympic-white',
    name: 'Olympic White',
    type: 'solid',
    primaryColor: '#F2EFE4',
  },
  {
    id: 'buttercream',
    name: 'Buttercream',
    type: 'solid',
    primaryColor: '#F3E5AB',
  },
  {
    id: 'butterscotch',
    name: 'Butterscotch Blonde',
    type: 'solid',
    primaryColor: '#E8BA62',
  },
  {
    id: 'fiesta-red',
    name: 'Fiesta Red',
    type: 'solid',
    primaryColor: '#DF483E',
  },
  {
    id: 'dakota-red',
    name: 'Candy Apple Red',
    type: 'solid',
    primaryColor: '#A6192E',
  },
  {
    id: 'surf-green',
    name: 'Surf Green',
    type: 'solid',
    primaryColor: '#9ED3C2',
  },
  {
    id: 'shell-pink',
    name: 'Shell Pink',
    type: 'solid',
    primaryColor: '#F3C8C8',
  },
  {
    id: 'lake-placid-blue',
    name: 'Lake Placid Blue',
    type: 'solid',
    primaryColor: '#2E6295',
  },
  {
    id: 'sonic-blue',
    name: 'Sonic Blue',
    type: 'solid',
    primaryColor: '#A9C8DF',
  },
  {
    id: 'sherwood-green',
    name: 'Sherwood Green',
    type: 'solid',
    primaryColor: '#1D5242',
  },
  {
    id: 'black',
    name: 'Black',
    type: 'solid',
    primaryColor: '#1A1B1E',
  },
];

export const FRETBOARD_OPTIONS = [
  { id: 'maple', name: 'Maple', hex: '#E3C18D', grain: '#C99E61', inlay: '#241F1B' },
  { id: 'roasted-maple', name: 'Roasted Maple', hex: '#B9834E', grain: '#8E5C2E', inlay: '#1F1A17' },
  { id: 'rosewood', name: 'Rosewood', hex: '#543222', grain: '#361D12', inlay: '#EDE8DC' },
  { id: 'ebony', name: 'Ebony', hex: '#23201E', grain: '#141210', inlay: '#F4F1EA' },
] as const;

export const PLASTIC_COLOR_SWATCHES: ColorSwatch[] = [
  { id: 'white', name: 'Pure White', hex: '#F9F9F7' },
  { id: 'parchment', name: 'Parchment', hex: '#EFECE1' },
  { id: 'aged-white', name: 'Aged White', hex: '#EAE0C8' },
  { id: 'cream', name: 'Cream', hex: '#E5D3A8' },
  { id: 'mint', name: 'Mint Green', hex: '#D4E2D4' },
  { id: 'black', name: 'Black', hex: '#1E1F22' },
  { id: 'chrome', name: 'Chrome', hex: '#D2D6DC' },
  { id: 'gold', name: 'Gold', hex: '#D8B35B' },
];
