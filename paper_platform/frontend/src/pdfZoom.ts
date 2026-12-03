export const MIN_PDF_ZOOM = 25;
export const MAX_PDF_ZOOM = 300;
export const PDF_ZOOM_STEP = 10;

export function parsePdfZoom(text: string): number | null {
  const clean = text.trim();
  if (!/^\d{1,3}$/.test(clean)) return null;
  const value = Number(clean);
  return value >= MIN_PDF_ZOOM && value <= MAX_PDF_ZOOM ? value : null;
}

export function stepPdfZoom(value: number, direction: -1 | 1): number {
  return Math.min(
    MAX_PDF_ZOOM,
    Math.max(MIN_PDF_ZOOM, value + direction * PDF_ZOOM_STEP),
  );
}
