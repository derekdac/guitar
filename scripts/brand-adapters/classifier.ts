import type { BodyModel } from '../../src/types/guitar';

const HTML_ENTITIES: Record<string, string> = {
  '&amp;': '&',
  '&lt;': '<',
  '&gt;': '>',
  '&quot;': '"',
  '&#39;': "'",
  '&#039;': "'",
  '&apos;': "'",
  '&#8217;': "'",
  '&#8216;': "'",
  '&#8220;': '"',
  '&#8221;': '"',
  '&#8211;': '-',
  '&#8212;': '-',
  '&#8242;': "'",
  '&#8243;': '"',
  '&nbsp;': ' ',
  '&reg;': '',
  '&trade;': '',
};

export function decodeHtmlEntities(input: string): string {
  return input
    .replace(/&[#a-z0-9]+;/gi, (match) => {
      const lower = match.toLowerCase();
      if (HTML_ENTITIES[lower] !== undefined) return HTML_ENTITIES[lower];
      const num = /^&#(\d+);$/.exec(match);
      if (num) return String.fromCharCode(Number(num[1]));
      const hex = /^&#x([0-9a-f]+);$/i.exec(match);
      if (hex) return String.fromCharCode(parseInt(hex[1], 16));
      return match;
    })
    .replace(/\s+/g, ' ')
    .trim();
}

export function cleanTitle(raw: string): string {
  return decodeHtmlEntities(raw)
    .replace(/\s+by\s+Carmedon\s+by\s+Carmedon/gi, ' by Carmedon')
    .replace(/\s+/g, ' ')
    .trim();
}

export function slugify(input: string): string {
  return input
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

const EXCLUDE_TITLE_RE =
  /\b(trem(olo)?\s*cover|back\s*plate|backplate|truss\s*rod|screws?|shield|blank|sheet|sticker|shirt|t-?shirt|tee\b|hat\b|cap\b|hoodie|gift\s*card|strap\b|loaded\s*pickguard|pre-?wired|prewired|wiring\s*harness|assembly|pickup\s*set|control\s*plate|neck\s*plate|jack\s*plate|cavity\s*cover|bracket|knob|switch\s*tip|bridge\b|saddle|tuner|neck\b|body\b|case\b|gig\s*bag|string\s*tree|retainer|ferrule|spring|claw|potentiometer|capacitor)\b/i;

const OTHER_MODEL_RE =
  /\b(p-?bass|precision\s*bass|jazz\s*bass|j-?bass|mustang\s*bass|bronco\s*bass|bass\s*pickguard|bass\s*vi|jaguar|jazzmaster|mustang|les\s*paul|sg\b|es-?335|acoustic|martin\b|taylor\b|gibson\b|prs\b|ibanez\b|flying\s*v|explorer|firebird|rickenbacker|gretsch|duo[\s-]*sonic|cyclone|toronado|starcaster|meteora|lead\s*ii|esquire|cabronita|musicmaster|bullet\s*b|super-?sonic|pawn\s*shop|paralle?l\s*universe)\b/i;

const STRAT_RE = /(?:^|[^a-z])strat(?:ocaster)?(?:[^a-z]|$)/i;
const TELE_RE = /(?:^|[^a-z])tele(?:caster)?(?:[^a-z]|$)/i;
const PICKGUARD_RE = /pick\s*guard|scratchplate/i;

export function isValidStratTelePickguard(
  title: string,
  options?: { requirePickguardWord?: boolean }
): boolean {
  const clean = cleanTitle(title);
  if (EXCLUDE_TITLE_RE.test(clean)) return false;
  if (OTHER_MODEL_RE.test(clean)) return false;

  const isStratOrTele = STRAT_RE.test(clean) || TELE_RE.test(clean);
  if (!isStratOrTele) return false;

  if (options?.requirePickguardWord !== false) {
    if (!PICKGUARD_RE.test(clean)) return false;
  }

  return true;
}

export function inferCompatibleModels(
  title: string,
  tags: string[] = [],
  variantTitles: string[] = []
): BodyModel[] {
  const clean = cleanTitle(title);
  const titleLower = clean.toLowerCase();
  const variantsLower = variantTitles.map((v) => v.toLowerCase()).join(' | ');
  const tagsLower = tags.join(' ').toLowerCase();

  const models = new Set<BodyModel>();

  if (STRAT_RE.test(clean)) {
    // Check explicit pickup layout options across variants first (e.g., Carmedon sells SSS, HSS, HH variants)
    const hasVariantSss = /\bsss\b|s\/s\/s|s-s-s|3\s*single/i.test(variantsLower);
    const hasVariantHss = /\bhss\b|h\/s\/s|h-s-s/i.test(variantsLower);
    const hasVariantHh = /\bhh\b|h\/h|h-h/i.test(variantsLower);

    if (hasVariantSss || hasVariantHss || hasVariantHh) {
      if (hasVariantSss) models.add('strat-sss');
      if (hasVariantHss) models.add('strat-hss');
      if (hasVariantHh) models.add('strat-hh');
    } else {
      // Otherwise infer from title (and tags as fallback)
      const isHss =
        /\bhss\b|h\/s\/s|h-s-s|fat\s*strat|lone\s*star|hum\/sing\/sing/i.test(titleLower) ||
        /\bhss\b/i.test(tagsLower);
      const isHh =
        /\bhh\b|h\/h|h-h|double\s*fat|dual\s*humbucker|big\s*apple/i.test(titleLower);
      const isSss =
        /\bsss\b|s\/s\/s|s-s-s/i.test(titleLower);

      if (isHss) models.add('strat-hss');
      if (isHh) models.add('strat-hh');
      if (isSss || (!isHss && !isHh)) models.add('strat-sss');
    }
  }

  if (TELE_RE.test(clean)) {
    const isDeluxe = /\bdeluxe\b|'72\s*deluxe|72\s*tele\s*deluxe|telecaster\s*deluxe|custom\s*deluxe/i.test(
      titleLower
    );
    const isThinline = /\bthinline\b|'69\s*thinline|72\s*thinline/i.test(titleLower);

    if (isDeluxe) models.add('tele-deluxe');
    if (isThinline) models.add('tele-thinline');
    if (!isDeluxe && !isThinline) models.add('tele-ss');
  }

  return Array.from(models);
}

export function inferMaterial(title: string, tags: string[] = []): string {
  const text = `${cleanTitle(title)} ${tags.join(' ')}`.toLowerCase();
  if (text.includes('tortoise') || text.includes('tort ')) return 'Tortoiseshell';
  if (text.includes('pearl') || text.includes('abalone') || text.includes('moto')) return 'Pearloid';
  if (text.includes('anodized') || text.includes('aluminum') || text.includes('chrome') || text.includes('brass') || text.includes('metal')) return 'Anodized / Metal';
  if (text.includes('carbon fiber')) return 'Carbon Fiber';
  if (text.includes('bakelite')) return 'Bakelite';
  if (text.includes('mint')) return 'Mint Green';
  if (text.includes('parchment')) return 'Parchment';
  if (text.includes('engraved') || text.includes('streamline') || text.includes('maybellene')) return 'Engraved';
  if (text.includes('psychedelic') || text.includes('printed') || text.includes('graphic') || text.includes('paisley') || text.includes('mcfly')) return 'Custom Graphic';
  if (text.includes('3-ply') || text.includes('3 ply') || text.includes('1-ply') || text.includes('1 ply') || text.includes('4-ply')) return 'Classic Ply';
  return 'Custom Graphic';
}

export function extractFenderPartNumber(title: string): string | null {
  // Fender part numbers look like 099-1360-000, 0991360000, 005-6199-000, 0056199000
  const m = /\b(0\d{2}[-\s]?\d{4}[-\s]?\d{3})\b/.exec(title);
  if (!m) return null;
  return m[1].replace(/[-\s]/g, '');
}
