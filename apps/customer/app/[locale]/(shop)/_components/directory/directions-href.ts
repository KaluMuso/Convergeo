export type DirectionsTarget = {
  lat: number;
  lng: number;
  landmark?: string | null;
};

/** Primary mobile deep link; the header also keeps a hidden web-maps fallback. */
export function buildGeoDirectionsHref(target: DirectionsTarget): string {
  const label = target.landmark?.trim() || `${target.lat},${target.lng}`;
  const encoded = encodeURIComponent(label);
  return `geo:${target.lat},${target.lng}?q=${target.lat},${target.lng}(${encoded})`;
}

export function buildWebDirectionsHref(target: DirectionsTarget): string {
  return `https://www.google.com/maps/dir/?api=1&destination=${target.lat},${target.lng}`;
}
