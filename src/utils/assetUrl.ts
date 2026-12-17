/**
 * Prefixes root-relative public asset URLs with Vite's configured `BASE_URL`
 * so assets resolve cleanly under subpaths such as `/guitar/`.
 */
export function withBase(url: string): string {
  if (!url) return url;
  if (url.startsWith('/') && !url.startsWith('//')) {
    const base = import.meta.env.BASE_URL || '/';
    return `${base.replace(/\/$/, '')}${url}`;
  }
  return url;
}
