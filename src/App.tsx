import { useEffect, useState } from 'react';
import { Check, RotateCcw, Share2 } from 'lucide-react';
import { GuitarCanvas } from './components/GuitarCanvas';
import { ControlPanel } from './components/ControlPanel';
import { MODEL_OPTIONS, BODY_FINISHES, FRETBOARD_OPTIONS } from './data/presets';
import { withBase } from './utils/assetUrl';
import {
  isPickguardCompatible,
  resolveCompatiblePickguard,
  useGuitarConfig,
} from './state/useGuitarConfig';
import type {
  BodyCatalogItem,
  BodyModel,
  PickguardCatalogItem,
  StageLayersManifest,
} from './types/guitar';

export function App() {
  const { config, updateConfig, resetConfig } = useGuitarConfig();
  const [catalog, setCatalog] = useState<PickguardCatalogItem[]>([]);
  const [bodies, setBodies] = useState<BodyCatalogItem[]>([]);
  const [stageManifest, setStageManifest] = useState<StageLayersManifest | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    fetch(withBase('/data/pickguards.json'))
      .then((res) => res.json())
      .then((data: PickguardCatalogItem[]) => setCatalog(data))
      .catch(() => setCatalog([]));

    fetch(withBase('/data/bodies.json'))
      .then((res) => res.json())
      .then((data: BodyCatalogItem[]) => setBodies(data))
      .catch(() => setBodies([]));

    fetch(withBase('/data/stage-layers.json'))
      .then((res) => res.json())
      .then((data: StageLayersManifest) => setStageManifest(data))
      .catch(() => setStageManifest(null));
  }, []);

  const rawPickguard = catalog.find((p) => p.id === config.pickguardId);
  const activePickguard = isPickguardCompatible(rawPickguard, config.model)
    ? rawPickguard
    : resolveCompatiblePickguard(catalog, config.model, config.pickguardId);

  // Guard URL-parsed or stale pickguard IDs so an incompatible guard never stays active
  useEffect(() => {
    if (catalog.length === 0 || config.pickguardId === 'custom-url') return;
    if (!isPickguardCompatible(rawPickguard, config.model)) {
      const fallback = resolveCompatiblePickguard(catalog, config.model, config.pickguardId);
      if (fallback && fallback.id !== config.pickguardId) {
        updateConfig({ pickguardId: fallback.id });
      }
    }
  }, [catalog, config.model, config.pickguardId, rawPickguard, updateConfig]);

  const activeModel = MODEL_OPTIONS.find((m) => m.id === config.model);
  const activeFinish =
    bodies.find((f) => f.id === config.bodyFinish) ??
    BODY_FINISHES.find((f) => f.id === config.bodyFinish);
  const activeFretboard = FRETBOARD_OPTIONS.find((f) => f.id === config.fretboard);

  const handleModelChange = (nextModel: BodyModel) => {
    if (nextModel === config.model) return;
    if (config.pickguardId !== 'custom-url') {
      const nextPg = resolveCompatiblePickguard(catalog, nextModel, config.pickguardId);
      if (nextPg && nextPg.id !== config.pickguardId) {
        updateConfig({ model: nextModel, pickguardId: nextPg.id });
        return;
      }
    }
    updateConfig({ model: nextModel });
  };

  const handleCopyShareLink = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-lockup">
          <h1 className="brand-title">Custom Shop Workbench</h1>
          <span className="brand-subtitle">Instant Photorealistic Studio</span>
        </div>

        <nav className="model-switcher" aria-label="Guitar model selector">
          {MODEL_OPTIONS.map((m) => (
            <button
              key={m.id}
              id={`model-${m.id}`}
              type="button"
              className={`model-btn ${config.model === m.id ? 'active' : ''}`}
              onClick={() => handleModelChange(m.id)}
              title={m.description}
            >
              {m.shortLabel}
            </button>
          ))}
        </nav>

        <div className="topbar-actions">
          <button
            id="btn-reset"
            type="button"
            className="btn"
            onClick={resetConfig}
            title="Reset to default build"
          >
            <RotateCcw size={14} />
            Reset
          </button>
          <button
            id="btn-share"
            type="button"
            className="btn btn-primary"
            onClick={handleCopyShareLink}
          >
            {copied ? <Check size={14} /> : <Share2 size={14} />}
            {copied ? 'Link Copied' : 'Share Build'}
          </button>
        </div>
      </header>

      <main className="workbench">
        <section className="stage-pane" aria-label="Interactive guitar preview">
          <GuitarCanvas
            config={config}
            stageManifest={stageManifest}
            activePickguard={activePickguard}
          />
          <div className="spec-strip">
            <span>
              <strong>{activeModel?.label}</strong>
            </span>
            <span>Body: <strong>{activeFinish?.name ?? config.bodyFinish}</strong></span>
            <span>Neck: <strong>{activeFretboard?.name}</strong></span>
            <span>
              Guard:{' '}
              <strong>
                {config.pickguardId === 'custom-url'
                  ? 'Custom Pickguard URL'
                  : activePickguard
                    ? `${activePickguard.brand} ${activePickguard.name}`
                    : 'Default'}
              </strong>
            </span>
          </div>
        </section>

        <ControlPanel
          config={config}
          catalog={catalog}
          bodies={bodies}
          onChange={updateConfig}
        />
      </main>
    </div>
  );
}

export default App;
