import React, { useEffect, useMemo, useState } from 'react';
import { ExternalLink, Upload } from 'lucide-react';
import type {
  BodyCatalogItem,
  GuitarConfig,
  HardwareFinish,
  PickguardCatalogItem,
} from '../types/guitar';
import {
  FRETBOARD_OPTIONS,
  PLASTIC_COLOR_SWATCHES,
} from '../data/presets';
import { withBase } from '../utils/assetUrl';

interface ControlPanelProps {
  config: GuitarConfig;
  catalog: PickguardCatalogItem[];
  bodies: BodyCatalogItem[];
  onChange: (patch: Partial<GuitarConfig>) => void;
}

type TabKey = 'body' | 'pickguards' | 'hardware';

const PAGE_SIZE = 48;

const PINNED_BRAND_ORDER = ['Carmedon', 'Fender'];

export const ControlPanel: React.FC<ControlPanelProps> = ({
  config,
  catalog,
  bodies,
  onChange,
}) => {
  const [activeTab, setActiveTab] = useState<TabKey>('body');
  const [search, setSearch] = useState('');
  const [selectedBrand, setSelectedBrand] = useState<string>('All');
  const [visibleCount, setVisibleCount] = useState<number>(PAGE_SIZE);

  useEffect(() => {
    setVisibleCount(PAGE_SIZE);
  }, [config.model, selectedBrand, search]);

  // Model + search filtered pool used to compute dynamic brand counts.
  // Always enforces model compatibility so mismatched layouts can never be applied.
  const modelAndSearchPool = useMemo(() => {
    const q = search.trim().toLowerCase();
    return catalog.filter((item) => {
      if (!item.compatibleModels.includes(config.model)) {
        return false;
      }
      if (q) {
        return (
          item.name.toLowerCase().includes(q) ||
          item.brand.toLowerCase().includes(q) ||
          item.material.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [catalog, config.model, search]);

  const brandPills = useMemo(() => {
    const allBrandSet = new Set(catalog.map((item) => item.brand));
    const counts = new Map<string, number>();
    for (const item of modelAndSearchPool) {
      counts.set(item.brand, (counts.get(item.brand) ?? 0) + 1);
    }

    const sortedBrands = Array.from(allBrandSet).sort((a, b) => {
      const aPinned = PINNED_BRAND_ORDER.indexOf(a);
      const bPinned = PINNED_BRAND_ORDER.indexOf(b);
      if (aPinned !== -1 && bPinned !== -1) return aPinned - bPinned;
      if (aPinned !== -1) return -1;
      if (bPinned !== -1) return 1;
      const diff = (counts.get(b) ?? 0) - (counts.get(a) ?? 0);
      return diff !== 0 ? diff : a.localeCompare(b);
    });

    return [
      { name: 'All', count: modelAndSearchPool.length },
      ...sortedBrands.map((name) => ({ name, count: counts.get(name) ?? 0 })),
    ];
  }, [catalog, modelAndSearchPool]);

  const filteredPickguards = useMemo(() => {
    if (selectedBrand === 'All') return modelAndSearchPool;
    return modelAndSearchPool.filter((item) => item.brand === selectedBrand);
  }, [modelAndSearchPool, selectedBrand]);

  const visiblePickguards = useMemo(
    () => filteredPickguards.slice(0, visibleCount),
    [filteredPickguards, visibleCount]
  );

  const hasMorePickguards = visibleCount < filteredPickguards.length;
  const isTeleModel = config.model.startsWith('tele-');

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        onChange({
          pickguardId: 'custom-url',
          customPickguardUrl: reader.result,
        });
      }
    };
    reader.readAsDataURL(file);
  };

  return (
    <aside className="controls-pane" aria-label="Guitar configuration controls">
      <div className="tabs-header" role="tablist">
        <button
          id="tab-body"
          type="button"
          role="tab"
          aria-selected={activeTab === 'body'}
          className={`tab-btn ${activeTab === 'body' ? 'active' : ''}`}
          onClick={() => setActiveTab('body')}
        >
          Body &amp; Neck
        </button>
        <button
          id="tab-pickguards"
          type="button"
          role="tab"
          aria-selected={activeTab === 'pickguards'}
          className={`tab-btn ${activeTab === 'pickguards' ? 'active' : ''}`}
          onClick={() => setActiveTab('pickguards')}
        >
          Pickguards ({filteredPickguards.length})
        </button>
        <button
          id="tab-hardware"
          type="button"
          role="tab"
          aria-selected={activeTab === 'hardware'}
          className={`tab-btn ${activeTab === 'hardware' ? 'active' : ''}`}
          onClick={() => setActiveTab('hardware')}
        >
          Pickups &amp; Knobs
        </button>
      </div>

      <div className="controls-scroll">
        {activeTab === 'body' && (
          <>
            <div className="section-block">
              <div className="section-label">
                <span>Body Finish ({bodies.length})</span>
                <span className="section-badge">
                  {isTeleModel ? 'Telecaster Bodies' : 'Stratocaster Bodies'}
                </span>
              </div>
              <div className="body-photo-grid">
                {bodies.map((body) => {
                  const isActive = config.bodyFinish === body.id;
                  const imgSrc = isTeleModel ? body.teleImageUrl : body.stratImageUrl;
                  return (
                    <div
                      key={body.id}
                      id={`finish-${body.id}`}
                      role="button"
                      tabIndex={0}
                      className={`body-card ${isActive ? 'active' : ''}`}
                      onClick={() => onChange({ bodyFinish: body.id })}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          onChange({ bodyFinish: body.id });
                        }
                      }}
                    >
                      <div className="body-thumb">
                        <img
                          src={withBase(imgSrc)}
                          alt={`${body.name} ${isTeleModel ? 'Telecaster' : 'Stratocaster'} guitar body`}
                          loading="lazy"
                          decoding="async"
                        />
                      </div>
                      <div className="body-meta">
                        <span className="body-name">{body.name}</span>
                        {body.productUrl && (
                          <a
                            href={body.productUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="pg-buy-link"
                            onClick={(e) => e.stopPropagation()}
                          >
                            Buy <ExternalLink size={10} />
                          </a>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
              <label className="inline-picker custom-hex-picker">
                <span>Custom Paint Hex Override:</span>
                <input
                  id="custom-body-color"
                  type="color"
                  value={config.bodyFinish.startsWith('#') ? config.bodyFinish : '#3B82F6'}
                  onChange={(e) => onChange({ bodyFinish: e.target.value })}
                />
                {config.bodyFinish.startsWith('#') && (
                  <span className="hex-value">{config.bodyFinish.toUpperCase()}</span>
                )}
              </label>
            </div>

            <div className="section-block">
              <div className="section-label">
                <span>Fretboard Wood</span>
              </div>
              <div className="swatch-grid">
                {FRETBOARD_OPTIONS.map((fb) => (
                  <button
                    key={fb.id}
                    id={`fretboard-${fb.id}`}
                    type="button"
                    className={`swatch-card ${config.fretboard === fb.id ? 'active' : ''}`}
                    onClick={() => onChange({ fretboard: fb.id })}
                  >
                    <span className="swatch-dot" style={{ background: fb.hex }} />
                    <span>{fb.name}</span>
                  </button>
                ))}
              </div>
            </div>
          </>
        )}

        {activeTab === 'hardware' && (
          <>
            <div className="section-block">
              <div className="section-label">
                <span>Pickup Covers</span>
              </div>
              <div className="swatch-grid">
                {PLASTIC_COLOR_SWATCHES.map((sw) => (
                  <button
                    key={sw.id}
                    id={`pickup-${sw.id}`}
                    type="button"
                    className={`swatch-card ${config.pickupCoverColor === sw.hex ? 'active' : ''}`}
                    onClick={() => onChange({ pickupCoverColor: sw.hex })}
                  >
                    <span className="swatch-dot" style={{ background: sw.hex }} />
                    <span>{sw.name}</span>
                  </button>
                ))}
              </div>
              <label className="inline-picker">
                <span>Custom Pickup Color:</span>
                <input
                  id="custom-pickup-color"
                  type="color"
                  value={config.pickupCoverColor}
                  onChange={(e) => onChange({ pickupCoverColor: e.target.value })}
                />
              </label>
            </div>

            <div className="section-block">
              <div className="section-label">
                <span>Control Knobs</span>
              </div>
              <div className="swatch-grid">
                {PLASTIC_COLOR_SWATCHES.map((sw) => (
                  <button
                    key={sw.id}
                    id={`knob-${sw.id}`}
                    type="button"
                    className={`swatch-card ${config.knobColor === sw.hex ? 'active' : ''}`}
                    onClick={() => onChange({ knobColor: sw.hex })}
                  >
                    <span className="swatch-dot" style={{ background: sw.hex }} />
                    <span>{sw.name}</span>
                  </button>
                ))}
              </div>
              <label className="inline-picker">
                <span>Custom Knob Color:</span>
                <input
                  id="custom-knob-color"
                  type="color"
                  value={config.knobColor}
                  onChange={(e) => onChange({ knobColor: e.target.value })}
                />
              </label>
            </div>

            <div className="section-block">
              <div className="section-label">
                <span>Selector Switch Tip</span>
              </div>
              <div className="swatch-grid">
                {PLASTIC_COLOR_SWATCHES.map((sw) => (
                  <button
                    key={sw.id}
                    id={`switch-${sw.id}`}
                    type="button"
                    className={`swatch-card ${config.switchTipColor === sw.hex ? 'active' : ''}`}
                    onClick={() => onChange({ switchTipColor: sw.hex })}
                  >
                    <span className="swatch-dot" style={{ background: sw.hex }} />
                    <span>{sw.name}</span>
                  </button>
                ))}
              </div>
            </div>

            <div className="section-block">
              <div className="section-label">
                <span>Bridge &amp; Metal Hardware</span>
              </div>
              <div className="swatch-grid">
                {(['chrome', 'gold', 'black'] as HardwareFinish[]).map((hw) => (
                  <button
                    key={hw}
                    id={`hw-${hw}`}
                    type="button"
                    className={`swatch-card ${config.hardwareFinish === hw ? 'active' : ''}`}
                    onClick={() => onChange({ hardwareFinish: hw })}
                  >
                    <span
                      className="swatch-dot"
                      style={{
                        background:
                          hw === 'chrome' ? '#D8DDE4' : hw === 'gold' ? '#DFBC65' : '#25272B',
                      }}
                    />
                    <span style={{ textTransform: 'capitalize' }}>{hw}</span>
                  </button>
                ))}
              </div>
            </div>
          </>
        )}

        {activeTab === 'pickguards' && (
          <>
            <div className="filter-bar">
              <input
                id="pickguard-search"
                type="search"
                className="search-input"
                placeholder="Search Carmedon, McFly, Fender, tortoise, pearloid..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <div className="pill-row">
                {brandPills.map((brand) => (
                  <button
                    key={brand.name}
                    type="button"
                    className={`filter-pill ${selectedBrand === brand.name ? 'active' : ''}`}
                    onClick={() => setSelectedBrand(brand.name)}
                  >
                    {brand.name} <span className="pill-count">({brand.count})</span>
                  </button>
                ))}
              </div>
            </div>

            {filteredPickguards.length === 0 ? (
              <div className="empty-catalog-state">
                No pickguards match your current filter. Try clearing the search or picking{' '}
                <strong>All</strong> brands.
              </div>
            ) : (
              <>
                <div className="pickguard-grid">
                  {visiblePickguards.map((pg) => {
                    const isActive = config.pickguardId === pg.id;
                    return (
                      <div
                        key={pg.id}
                        id={`pg-card-${pg.id}`}
                        role="button"
                        tabIndex={0}
                        className={`pg-card ${isActive ? 'active' : ''}`}
                        onClick={() => onChange({ pickguardId: pg.id })}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            onChange({ pickguardId: pg.id });
                          }
                        }}
                      >
                        <div className="pg-thumb">
                          <img
                            src={withBase(pg.imageUrl)}
                            alt={`${pg.brand} ${pg.name}`}
                            loading="lazy"
                            decoding="async"
                          />
                        </div>
                        <div className="pg-meta">
                          <span className="pg-brand">{pg.brand}</span>
                          <span className="pg-name" title={pg.name}>
                            {pg.name}
                          </span>
                          <div className="pg-footer">
                            <span className="pg-price">{pg.price ?? pg.material}</span>
                            <a
                              href={pg.productUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="pg-buy-link"
                              onClick={(e) => e.stopPropagation()}
                              title={`Buy ${pg.name} from ${pg.brand}`}
                            >
                              Buy <ExternalLink size={11} />
                            </a>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>

                {hasMorePickguards && (
                  <div className="catalog-pagination">
                    <span className="pagination-status">
                      Showing {visiblePickguards.length} of {filteredPickguards.length} pickguards
                    </span>
                    <div className="pagination-actions">
                      <button
                        type="button"
                        className="btn"
                        onClick={() => setVisibleCount((c) => c + PAGE_SIZE)}
                      >
                        Load more ({Math.min(PAGE_SIZE, filteredPickguards.length - visibleCount)})
                      </button>
                      <button
                        type="button"
                        className="btn"
                        onClick={() => setVisibleCount(filteredPickguards.length)}
                      >
                        Show all ({filteredPickguards.length})
                      </button>
                    </div>
                  </div>
                )}
              </>
            )}

            <div className="custom-upload-box">
              <div className="section-label" style={{ marginBottom: 6 }}>
                <span>Test Any Online Pickguard Image</span>
              </div>
              <input
                id="custom-pg-url"
                type="url"
                className="search-input"
                placeholder="Paste image URL from any aftermarket site..."
                value={config.customPickguardUrl}
                onChange={(e) =>
                  onChange({ pickguardId: 'custom-url', customPickguardUrl: e.target.value })
                }
              />
              <div style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 8 }}>
                <label className="btn" style={{ fontSize: '0.76rem', padding: '5px 10px' }}>
                  <Upload size={13} />
                  Upload Image
                  <input
                    type="file"
                    accept="image/*"
                    style={{ display: 'none' }}
                    onChange={handleFileUpload}
                  />
                </label>
                {config.pickguardId === 'custom-url' && config.customPickguardUrl && (
                  <span style={{ fontSize: '0.75rem', color: 'var(--accent)' }}>
                    Custom pickguard active
                  </span>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </aside>
  );
};
