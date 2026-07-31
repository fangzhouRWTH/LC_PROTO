import type { Region, TrainingCatalog, TrainingPath, Vec3 } from "../types";

export type Bounds = {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
};

const PAD_METERS = 4;

export function getCatalogBounds(catalog: TrainingCatalog, paths: TrainingPath[]): Bounds {
  let minX = Number.POSITIVE_INFINITY;
  let maxX = Number.NEGATIVE_INFINITY;
  let minY = Number.POSITIVE_INFINITY;
  let maxY = Number.NEGATIVE_INFINITY;

  const includePoint = (point: Vec3) => {
    minX = Math.min(minX, point[0]);
    maxX = Math.max(maxX, point[0]);
    minY = Math.min(minY, point[1]);
    maxY = Math.max(maxY, point[1]);
  };

  catalog.regions.forEach((region) => {
    includePoint(region.bbox_min);
    includePoint(region.bbox_max);
    includePoint(region.centroid);
  });

  paths.forEach((path) => {
    includePoint(path.start);
    includePoint(path.goal);
    path.waypoints.forEach(includePoint);
  });

  if (!Number.isFinite(minX) || !Number.isFinite(maxX) || !Number.isFinite(minY) || !Number.isFinite(maxY)) {
    return { minX: -10, maxX: 10, minY: -10, maxY: 10 };
  }

  return {
    minX: minX - PAD_METERS,
    maxX: maxX + PAD_METERS,
    minY: minY - PAD_METERS,
    maxY: maxY + PAD_METERS,
  };
}

export function makeRegionPolygons(region: Region): string[] {
  if (region.polygons?.length) {
    return region.polygons.map((polygon) =>
      polygon.map((point) => `${point[0]},${point[1]}`).join(" "),
    );
  }

  const [minX, minY] = region.bbox_min;
  const [maxX, maxY] = region.bbox_max;
  return [`${minX},${minY} ${maxX},${minY} ${maxX},${maxY} ${minX},${maxY}`];
}

export function uniqueSorted(values: string[]): string[] {
  return Array.from(new Set(values)).sort((a, b) => a.localeCompare(b));
}

export function formatLabel(value: string): string {
  return value.replaceAll("_", " ");
}

export function summarizeMeters(value: number): string {
  if (value >= 1000) {
    return `${(value / 1000).toFixed(2)} km`;
  }

  return `${value.toFixed(1)} m`;
}

export type PathComplexityStats = {
  distinctLabelCount: number;
  regionCount: number;
  labels: string[];
  score: number;
};

export function makeRegionLabelLookup(catalog: TrainingCatalog): Map<string, string> {
  return new Map(catalog.regions.map((region) => [region.region_id, region.label]));
}

export function getPathComplexityStats(
  path: TrainingPath,
  regionLabels: Map<string, string>,
): PathComplexityStats {
  const labels = path.source_regions.map((regionId) => regionLabels.get(regionId) ?? regionId);
  const uniqueLabels = Array.from(new Set(labels)).sort((a, b) => a.localeCompare(b));
  const regionCount = path.source_regions.length;

  return {
    distinctLabelCount: uniqueLabels.length,
    regionCount,
    labels: uniqueLabels,
    score: uniqueLabels.length * 100 + regionCount * 10 + path.expected_length_m / 100,
  };
}

export function getRegionColor(label: string): string {
  const colors: Record<string, string> = {
    arcade_street: "#0ea5a4",
    corridor_walkway: "#6366f1",
    entrance: "#2563eb",
    covered_street: "#64748b",
    indoor_area: "#a855f7",
    open_street: "#16a34a",
    outdoor_area: "#ca8a04",
    plaza: "#f97316",
    stairs_area: "#dc2626",
  };

  return colors[label] ?? "#475569";
}

export function clampCount(value: number, max: number): number {
  if (!Number.isFinite(value)) {
    return 0;
  }

  return Math.max(0, Math.min(max, Math.round(value)));
}
