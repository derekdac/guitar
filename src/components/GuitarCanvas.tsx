import React, { useEffect, useRef, useState } from 'react';
import { Download } from 'lucide-react';
import { PLASTIC_COLOR_SWATCHES } from '../data/presets';
import { isPickguardCompatible } from '../state/useGuitarConfig';
import { withBase } from '../utils/assetUrl';
import type {
  GuitarConfig,
  ModelStageLayers,
  PickguardBox,
  PickguardCatalogItem,
  StageLayersManifest,
} from '../types/guitar';

interface GuitarCanvasProps {
  config: GuitarConfig;
  stageManifest: StageLayersManifest | null;
  activePickguard?: PickguardCatalogItem;
}

function hexToRgb(hex: string): [number, number, number] | null {
  const clean = hex.trim().replace(/^#/, '');
  if (!/^[0-9a-fA-F]{6}$/.test(clean)) return null;
  return [
    parseInt(clean.slice(0, 2), 16),
    parseInt(clean.slice(2, 4), 16),
    parseInt(clean.slice(4, 6), 16),
  ];
}

/**
 * Maps a hex color to the matching pre-processed plastic layer key.
 * Returns `customHex` only when the user picked a custom color far from any preset swatch.
 */
function resolvePlasticLayer(hex: string): { key: string; customHex: string | null } {
  const normalized = hex.trim().toUpperCase();
  const exact = PLASTIC_COLOR_SWATCHES.find((sw) => sw.hex.toUpperCase() === normalized);
  if (exact) {
    return { key: exact.id, customHex: null };
  }

  const rgb = hexToRgb(normalized);
  if (!rgb) {
    return { key: 'white', customHex: null };
  }

  let bestId = 'white';
  let bestDist = Infinity;
  for (const sw of PLASTIC_COLOR_SWATCHES) {
    const swRgb = hexToRgb(sw.hex);
    if (!swRgb) continue;
    const dist = Math.hypot(rgb[0] - swRgb[0], rgb[1] - swRgb[1], rgb[2] - swRgb[2]);
    if (dist < bestDist) {
      bestDist = dist;
      bestId = sw.id;
    }
  }

  // Close to a known swatch (e.g. default #F5F2E6 -> parchment): use the crisp pre-processed layer directly.
  if (bestDist <= 28) {
    return { key: bestId, customHex: null };
  }
  return { key: 'white', customHex: normalized };
}

/**
 * Zero-flicker layer image: keeps the previous decoded image on screen while
 * the next layer decodes in the background, then swaps immediately.
 */
const LayerImage: React.FC<{
  src?: string;
  alt: string;
  className?: string;
  style?: React.CSSProperties;
}> = ({ src, alt, className = 'guitar-layer', style }) => {
  const resolvedSrc = src ? withBase(src) : undefined;
  const [displayedSrc, setDisplayedSrc] = useState<string | undefined>(resolvedSrc);
  const activeReq = useRef<string | undefined>(resolvedSrc);

  useEffect(() => {
    activeReq.current = resolvedSrc;
    if (!resolvedSrc) {
      setDisplayedSrc(undefined);
      return;
    }
    if (resolvedSrc === displayedSrc) return;

    let cancelled = false;
    const img = new Image();
    img.src = resolvedSrc;

    const commit = () => {
      if (!cancelled && activeReq.current === resolvedSrc) {
        setDisplayedSrc(resolvedSrc);
      }
    };

    if (img.complete && img.naturalWidth > 0) {
      commit();
    } else {
      img.onload = commit;
      img.onerror = commit;
    }

    return () => {
      cancelled = true;
    };
  }, [resolvedSrc, displayedSrc]);

  if (!displayedSrc) return null;

  return (
    <img
      src={displayedSrc}
      alt={alt}
      className={className}
      style={style}
      draggable={false}
    />
  );
};

function loadCanvasImage(src: string): Promise<HTMLImageElement | null> {
  return new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = withBase(src);
  });
}

function getPickguardBox(
  modelLayers: ModelStageLayers,
  manifest: StageLayersManifest,
  config: GuitarConfig,
  activePickguard?: PickguardCatalogItem
): PickguardBox {
  if (config.pickguardId === 'custom-url' && config.customPickguardUrl) {
    return modelLayers.pickguardBox;
  }
  const templateKey =
    activePickguard?.overlayTemplate ||
    (config.model.startsWith('strat') ? 'strat' : config.model);
  return manifest.pickguardTemplates[templateKey] ?? modelLayers.pickguardBox;
}

export const GuitarCanvas: React.FC<GuitarCanvasProps> = ({
  config,
  stageManifest,
  activePickguard,
}) => {
  const [isSaving, setIsSaving] = useState(false);

  const modelLayers = stageManifest?.models[config.model] ?? null;
  const stageW = modelLayers?.width ?? stageManifest?.stageWidth ?? 756;
  const stageH = modelLayers?.height ?? stageManifest?.stageHeight ?? 1344;

  const baseSrc = modelLayers?.baseImage ?? `/assets/${config.model}.jpg`;

  const isCustomBodyHex =
    config.bodyFinish.startsWith('#') && !modelLayers?.bodyFinishes[config.bodyFinish];
  const bodyPresetSrc = modelLayers?.bodyFinishes[config.bodyFinish];
  const fretboardSrc = modelLayers?.fretboards[config.fretboard];
  const hardwareSrc = modelLayers?.hardware[config.hardwareFinish];

  const pickupLayer = resolvePlasticLayer(config.pickupCoverColor);
  const knobLayer = resolvePlasticLayer(config.knobColor);
  const switchLayer = resolvePlasticLayer(config.switchTipColor);

  const pickupSrc = modelLayers?.pickups[pickupLayer.key];
  const knobSrc = modelLayers?.knobs[knobLayer.key];
  const switchSrc = modelLayers?.switch[switchLayer.key];
  const stringsTopSrc = modelLayers?.stringsTop;

  const isCustomPickguard = config.pickguardId === 'custom-url' && Boolean(config.customPickguardUrl);
  const compatiblePickguard = isPickguardCompatible(activePickguard, config.model)
    ? activePickguard
    : undefined;
  const pickguardSrc = isCustomPickguard
    ? config.customPickguardUrl
    : compatiblePickguard?.overlayImageUrl;

  const pgBox =
    modelLayers && stageManifest
      ? getPickguardBox(modelLayers, stageManifest, config, compatiblePickguard)
      : null;

  const pgPositionStyle: React.CSSProperties | undefined = pgBox
    ? {
        left: `${(pgBox.x / stageW) * 100}%`,
        top: `${(pgBox.y / stageH) * 100}%`,
        width: `${(pgBox.width / stageW) * 100}%`,
        height: `${(pgBox.height / stageH) * 100}%`,
        objectFit: isCustomPickguard ? 'cover' : 'fill',
        transform: isCustomPickguard
          ? `translate(${config.customOffsetX}%, ${config.customOffsetY}%) scale(${config.customScale})`
          : undefined,
      }
    : undefined;

  const handleSaveImage = async () => {
    if (!modelLayers || !stageManifest || isSaving) return;
    setIsSaving(true);
    try {
      const canvas = document.createElement('canvas');
      canvas.width = stageW;
      canvas.height = stageH;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      // 1. Base stock studio guitar photo
      const baseImg = await loadCanvasImage(baseSrc);
      if (baseImg) {
        ctx.drawImage(baseImg, 0, 0, stageW, stageH);
      }

      // 2. Body finish layer (preset WebP or custom hex + studio shading)
      if (isCustomBodyHex) {
        const [bodyMaskImg, bodyShadingImg] = await Promise.all([
          loadCanvasImage(modelLayers.bodyMask),
          loadCanvasImage(modelLayers.bodyShading),
        ]);
        if (bodyMaskImg) {
          const bodyScratch = document.createElement('canvas');
          bodyScratch.width = stageW;
          bodyScratch.height = stageH;
          const bctx = bodyScratch.getContext('2d');
          if (bctx) {
            bctx.fillStyle = config.bodyFinish;
            bctx.fillRect(0, 0, stageW, stageH);
            if (bodyShadingImg) {
              bctx.globalCompositeOperation = 'multiply';
              bctx.drawImage(bodyShadingImg, 0, 0, stageW, stageH);
            }
            bctx.globalCompositeOperation = 'destination-in';
            bctx.drawImage(bodyMaskImg, 0, 0, stageW, stageH);
            ctx.drawImage(bodyScratch, 0, 0);
          }
        }
      } else if (bodyPresetSrc) {
        const bodyImg = await loadCanvasImage(bodyPresetSrc);
        if (bodyImg) ctx.drawImage(bodyImg, 0, 0, stageW, stageH);
      }

      // 3. Fretboard layer
      if (fretboardSrc) {
        const fbImg = await loadCanvasImage(fretboardSrc);
        if (fbImg) ctx.drawImage(fbImg, 0, 0, stageW, stageH);
      }

      // 4. Pickguard overlay clipped inside exact pickguard mask + shading
      if (pickguardSrc && pgBox) {
        const [pgImg, pgMaskImg] = await Promise.all([
          loadCanvasImage(pickguardSrc),
          loadCanvasImage(modelLayers.pickguardMask),
        ]);
        if (pgImg && pgMaskImg) {
          const pgScratch = document.createElement('canvas');
          pgScratch.width = stageW;
          pgScratch.height = stageH;
          const pctx = pgScratch.getContext('2d');
          if (pctx) {
            // Opaque neutral underlay prevents any transparent interior pixel from leaking the stock base guard
            pctx.fillStyle = '#26262a';
            pctx.fillRect(0, 0, stageW, stageH);
            if (isCustomPickguard) {
              pctx.save();
              const cx = pgBox.x + pgBox.width / 2 + (config.customOffsetX / 100) * pgBox.width;
              const cy = pgBox.y + pgBox.height / 2 + (config.customOffsetY / 100) * pgBox.height;
              pctx.translate(cx, cy);
              pctx.scale(config.customScale, config.customScale);
              pctx.drawImage(pgImg, -pgBox.width / 2, -pgBox.height / 2, pgBox.width, pgBox.height);
              pctx.restore();
            } else {
              pctx.drawImage(pgImg, pgBox.x, pgBox.y, pgBox.width, pgBox.height);
            }
            pctx.globalCompositeOperation = 'destination-in';
            pctx.drawImage(pgMaskImg, 0, 0, stageW, stageH);
            ctx.drawImage(pgScratch, 0, 0);
          }
        }
      }

      const pgShadingImg = await loadCanvasImage(modelLayers.pickguardShading);
      if (pgShadingImg) ctx.drawImage(pgShadingImg, 0, 0, stageW, stageH);

      // 5. Hardware, pickups, knobs, switch tip, and strings on top
      const drawTintedPart = async (src: string | undefined, customHex: string | null) => {
        if (!src) return;
        const partImg = await loadCanvasImage(src);
        if (!partImg) return;
        if (!customHex) {
          ctx.drawImage(partImg, 0, 0, stageW, stageH);
          return;
        }
        const scratch = document.createElement('canvas');
        scratch.width = stageW;
        scratch.height = stageH;
        const sctx = scratch.getContext('2d');
        if (!sctx) return;
        sctx.drawImage(partImg, 0, 0, stageW, stageH);
        sctx.globalCompositeOperation = 'multiply';
        sctx.fillStyle = customHex;
        sctx.fillRect(0, 0, stageW, stageH);
        sctx.globalCompositeOperation = 'destination-in';
        sctx.drawImage(partImg, 0, 0, stageW, stageH);
        ctx.drawImage(scratch, 0, 0);
      };

      if (hardwareSrc) {
        const hwImg = await loadCanvasImage(hardwareSrc);
        if (hwImg) ctx.drawImage(hwImg, 0, 0, stageW, stageH);
      }
      await drawTintedPart(pickupSrc, pickupLayer.customHex);
      await drawTintedPart(knobSrc, knobLayer.customHex);
      await drawTintedPart(switchSrc, switchLayer.customHex);

      if (stringsTopSrc) {
        const stImg = await loadCanvasImage(stringsTopSrc);
        if (stImg) ctx.drawImage(stImg, 0, 0, stageW, stageH);
      }

      const finishSlug = config.bodyFinish.replace(/^#/, 'hex-');
      const pgSlug = activePickguard?.id ?? config.pickguardId;
      const a = document.createElement('a');
      a.href = canvas.toDataURL('image/png');
      a.download = `${config.model}-${finishSlug}-${pgSlug}.png`;
      a.click();
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="guitar-canvas-wrap">
      <div
        id="guitar-svg-preview"
        className="guitar-stage-frame"
        style={{ aspectRatio: `${stageW} / ${stageH}` }}
      >
        {/* 1. Base stock studio guitar photo */}
        <LayerImage
          src={baseSrc}
          alt={`${config.model} guitar base`}
          className="guitar-base-img"
        />

        {/* 2. Pre-processed photorealistic body finish (or custom hex + studio shading) */}
        {modelLayers && isCustomBodyHex && (
          <>
            <div
              className="guitar-layer guitar-layer-body-tint"
              style={{
                backgroundColor: config.bodyFinish,
                maskImage: `url(${withBase(modelLayers.bodyMask)})`,
                WebkitMaskImage: `url(${withBase(modelLayers.bodyMask)})`,
              }}
              aria-hidden="true"
            />
            <LayerImage
              src={modelLayers.bodyShading}
              alt=""
              className="guitar-layer guitar-layer-shading"
            />
          </>
        )}
        {!isCustomBodyHex && bodyPresetSrc && (
          <LayerImage src={bodyPresetSrc} alt="" className="guitar-layer" />
        )}

        {/* 3. Pre-processed fretboard wood layer */}
        {fretboardSrc && <LayerImage src={fretboardSrc} alt="" className="guitar-layer" />}

        {/* 4. Pre-processed pickguard overlay clipped to exact pickguard mask + shading */}
        {modelLayers && pickguardSrc && pgPositionStyle && (
          <div
            className="guitar-layer guitar-layer-clip"
            style={{
              backgroundColor: '#26262a',
              maskImage: `url(${withBase(modelLayers.pickguardMask)})`,
              WebkitMaskImage: `url(${withBase(modelLayers.pickguardMask)})`,
            }}
          >
            <LayerImage
              src={pickguardSrc}
              alt={compatiblePickguard ? `${compatiblePickguard.brand} ${compatiblePickguard.name}` : 'Custom pickguard'}
              className="guitar-layer-pickguard-img"
              style={pgPositionStyle}
            />
          </div>
        )}
        {modelLayers && (
          <LayerImage src={modelLayers.pickguardShading} alt="" className="guitar-layer" />
        )}

        {/* 5. Top hardware, pickup covers, control knobs, switch tip, and strings */}
        {hardwareSrc && <LayerImage src={hardwareSrc} alt="" className="guitar-layer" />}

        {pickupSrc && <LayerImage src={pickupSrc} alt="" className="guitar-layer" />}
        {pickupSrc && pickupLayer.customHex && (
          <div
            className="guitar-layer guitar-layer-part-tint"
            style={{
              backgroundColor: pickupLayer.customHex,
              maskImage: `url(${pickupSrc})`,
              WebkitMaskImage: `url(${pickupSrc})`,
            }}
            aria-hidden="true"
          />
        )}

        {knobSrc && <LayerImage src={knobSrc} alt="" className="guitar-layer" />}
        {knobSrc && knobLayer.customHex && (
          <div
            className="guitar-layer guitar-layer-part-tint"
            style={{
              backgroundColor: knobLayer.customHex,
              maskImage: `url(${knobSrc})`,
              WebkitMaskImage: `url(${knobSrc})`,
            }}
            aria-hidden="true"
          />
        )}

        {switchSrc && <LayerImage src={switchSrc} alt="" className="guitar-layer" />}
        {stringsTopSrc && <LayerImage src={stringsTopSrc} alt="" className="guitar-layer" />}
      </div>

      <div className="stage-actions-bar">
        <button
          id="btn-save-image"
          type="button"
          className="btn"
          onClick={handleSaveImage}
          disabled={!modelLayers || isSaving}
          title="Download photorealistic PNG of your custom build"
        >
          <Download size={14} />
          {isSaving ? 'Saving PNG...' : 'Save Image'}
        </button>
      </div>
    </div>
  );
};
