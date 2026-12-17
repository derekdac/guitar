# Stratocaster & Telecaster Customizer

Interactive client-side workbench for configuring Fender Stratocaster and Telecaster builds and previewing real aftermarket pickguards.

## Features

- **6 Guitar Layouts**: Stratocaster (SSS, HSS, HH) and Telecaster (SS, Deluxe, Thinline).
- **13 Body Finishes**: 3-Tone Sunburst, 2-Tone Sunburst, Olympic White, Buttercream, Butterscotch Blonde, Fiesta Red, Dakota Red, Surf Green, Shell Pink, Lake Placid Blue, Sonic Blue, Sherwood Green, and Gloss Black.
- **617 Real Pickguards**: Pre-processed, aligned overlays from Fender, Carmedon, Decoboom, Quick Guards, Axetreme Creations, and Allparts, each with direct **Buy** links to the source listing.
- **Instant Client-Side Compositing**: Photorealistic multi-layer WebP compositing runs directly in the browser with zero external API keys or backend services.
- **Hardware & Plastics Customization**: Swap fretboard woods, pickup covers, knobs, switch tips, and hardware finishes.
- **PNG Export**: Save the current build directly as a PNG image.

## Quickstart

```bash
npm install
npm run dev
```

The dev server starts on `http://localhost:5179`.

### Other Commands

```bash
npm test       # Run unit tests (Vitest)
npm run build  # Type-check and build production bundle to dist/
```

## Tech Stack

- **Frontend**: Vite, React 19, TypeScript, custom CSS, Lucide icons
- **Testing**: Vitest
- **Asset Pipeline**: Python (Pillow, NumPy) in `scripts/build-overlay-layers.py` and TypeScript catalog scraper in `scripts/scrape-pickguards.ts`

## Assets

`public/` includes the pre-processed WebP guitar layers (`public/layers/`), aligned pickguard overlays (`public/pickguards-overlay/`), cached source pickguard photos (`public/pickguards/`), and catalog metadata (`public/data/`). Because these assets are bundled directly, the app works immediately after `npm install` without re-running the scraper or image pipeline.
