import { useState } from "react";
import { AlertTriangle, Compass, MapPinned } from "lucide-react";
import type { BasemapOverlay, LayerState, Region, TrainingCatalog, TrainingPath, Vec3 } from "../types";
import {
  formatLabel,
  getCatalogBounds,
  getRegionColor,
  summarizeMeters,
} from "../lib/catalog";

type ViewDirection = "north" | "east" | "south" | "west";

const VIEW_DIRECTIONS: Array<{ value: ViewDirection; label: string; angle: number }> = [
  { value: "north", label: "North up", angle: 0 },
  { value: "east", label: "East up", angle: 90 },
  { value: "south", label: "South up", angle: 180 },
  { value: "west", label: "West up", angle: 270 },
];

const COMPASS_ROTATION: Record<ViewDirection, number> = {
  north: 0,
  east: -90,
  south: 180,
  west: 90,
};

type Bounds2D = {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
};

type MapPreviewProps = {
  catalog: TrainingCatalog;
  paths: TrainingPath[];
  selectedPath?: TrainingPath;
  layers: LayerState;
  basemap?: BasemapOverlay;
  basemapUrl?: string;
};

function orientPoint(point: Vec3, direction: ViewDirection): Vec3 {
  const [x, y, z] = point;

  if (direction === "east") {
    return [-y, x, z];
  }

  if (direction === "south") {
    return [-x, -y, z];
  }

  if (direction === "west") {
    return [y, -x, z];
  }

  return point;
}

function toPoint(point: Vec3, direction: ViewDirection): string {
  const [x, y] = orientPoint(point, direction);
  return `${x},${y}`;
}

function makeViewBounds(bounds: Bounds2D, direction: ViewDirection): Bounds2D {
  const corners: Vec3[] = [
    [bounds.minX, bounds.minY, 0],
    [bounds.maxX, bounds.minY, 0],
    [bounds.maxX, bounds.maxY, 0],
    [bounds.minX, bounds.maxY, 0],
  ];
  const points = corners.map((point) => orientPoint(point, direction));
  const xs = points.map((point) => point[0]);
  const ys = points.map((point) => point[1]);

  return {
    minX: Math.min(...xs),
    maxX: Math.max(...xs),
    minY: Math.min(...ys),
    maxY: Math.max(...ys),
  };
}

function resolveBasemapBounds(basemap: BasemapOverlay | undefined, fallback: Bounds2D): Bounds2D | undefined {
  if (!basemap) {
    return undefined;
  }

  return basemap.bounds ?? fallback;
}

function basemapTransform(
  direction: ViewDirection,
  bounds: Bounds2D,
  rotationDeg = 0,
  flipX?: boolean,
  flipY?: boolean,
): string {
  const centerX = (bounds.minX + bounds.maxX) * 0.5;
  const centerY = (bounds.minY + bounds.maxY) * 0.5;
  const transforms = [orientationMatrix(direction)];
  if (rotationDeg !== 0) {
    transforms.push(`rotate(${rotationDeg} ${centerX} ${centerY})`);
  }
  if (flipX) {
    transforms.push(`translate(${bounds.minX + bounds.maxX} 0) scale(-1 1)`);
  }
  if (flipY) {
    transforms.push(`translate(0 ${bounds.minY + bounds.maxY}) scale(1 -1)`);
  }
  return transforms.join(" ");
}

function makeViewRegionPolygons(region: Region, direction: ViewDirection): string[] {
  if (region.polygons?.length) {
    return region.polygons.map((polygon) =>
      polygon.map((point) => toPoint(point, direction)).join(" "),
    );
  }

  const [minX, minY, minZ] = region.bbox_min;
  const [maxX, maxY] = region.bbox_max;
  const polygon: Vec3[] = [
    [minX, minY, minZ],
    [maxX, minY, minZ],
    [maxX, maxY, minZ],
    [minX, maxY, minZ],
  ];
  return [polygon.map((point) => toPoint(point, direction)).join(" ")];
}

function orientationMatrix(direction: ViewDirection): string {
  if (direction === "east") {
    return "matrix(0 1 -1 0 0 0)";
  }

  if (direction === "south") {
    return "matrix(-1 0 0 -1 0 0)";
  }

  if (direction === "west") {
    return "matrix(0 -1 1 0 0 0)";
  }

  return "matrix(1 0 0 1 0 0)";
}

function regionCenter(region: Region): Vec3 {
  return region.centroid;
}

export function MapPreview({
  catalog,
  paths,
  selectedPath,
  layers,
  basemap,
  basemapUrl,
}: MapPreviewProps) {
  const [viewDirection, setViewDirection] = useState<ViewDirection>("north");
  const bounds = getCatalogBounds(catalog, selectedPath ? [selectedPath] : paths);
  const fallbackBasemap: BasemapOverlay | undefined = basemapUrl ? { url: basemapUrl, opacity: 0.42 } : undefined;
  const activeBasemap = basemap ?? fallbackBasemap;
  const basemapBounds = resolveBasemapBounds(activeBasemap, getCatalogBounds(catalog, catalog.paths));
  const viewBounds = makeViewBounds(bounds, viewDirection);
  const viewWidth = viewBounds.maxX - viewBounds.minX;
  const viewHeight = viewBounds.maxY - viewBounds.minY;
  const viewBox = `${viewBounds.minX} ${viewBounds.minY} ${viewWidth} ${viewHeight}`;
  const selected = selectedPath ?? paths[0];
  const selectedLength = selected ? summarizeMeters(selected.expected_length_m) : "0 m";
  const activeDirection = VIEW_DIRECTIONS.find((item) => item.value === viewDirection) ?? VIEW_DIRECTIONS[0];
  const visibleBasemap =
    layers.basemap && activeBasemap && basemapBounds
      ? { overlay: activeBasemap, bounds: basemapBounds }
      : undefined;

  return (
    <section className="map-panel" aria-label="2D map preview">
      <div className="map-toolbar">
        <div>
          <p className="eyebrow">2D Preview</p>
          <h2>{catalog.block_id}</h2>
        </div>
        <div className="map-meta">
          <MapPinned size={16} aria-hidden="true" />
          <span>{paths.length} visible paths</span>
          <span>{selectedLength}</span>
          <label className="map-direction-control">
            <Compass size={15} aria-hidden="true" />
            <select
              value={viewDirection}
              onChange={(event) => setViewDirection(event.target.value as ViewDirection)}
              title="View direction"
            >
              {VIEW_DIRECTIONS.map((direction) => (
                <option key={direction.value} value={direction.value}>
                  {direction.label}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <div className="map-stage">
        <div className="map-compass" aria-label={`True north, ${activeDirection.label}`} title={`True north, ${activeDirection.label}`}>
          <svg
            className="map-north-icon"
            viewBox="0 0 48 48"
            aria-hidden="true"
            style={{ transform: `rotate(${COMPASS_ROTATION[viewDirection]}deg)` }}
          >
            <circle className="map-north-ring" cx="24" cy="24" r="20" />
            <path className="map-north-arrow" d="M24 5.5 34.5 36 24 30.5 13.5 36 24 5.5Z" />
            <path className="map-north-spine" d="M24 12.5v17" />
            <path className="map-north-cross" d="M18.5 36h11" />
          </svg>
        </div>
        <svg className="map-svg" viewBox={viewBox} role="img" aria-label={`Scenario map layers, ${activeDirection.label}`}>
          <defs>
            <pattern
              id="grid"
              width="4"
              height="4"
              patternUnits="userSpaceOnUse"
              patternTransform="translate(0 0)"
            >
              <path d="M 4 0 L 0 0 0 4" fill="none" stroke="#d8dee8" strokeWidth="0.08" />
            </pattern>
            <filter id="pathGlow" x="-10%" y="-10%" width="120%" height="120%">
              <feDropShadow dx="0" dy="0" stdDeviation="0.45" floodColor="#0f766e" floodOpacity="0.6" />
            </filter>
          </defs>

          <g transform={`translate(0 ${viewBounds.maxY + viewBounds.minY}) scale(1 -1)`}>
            {visibleBasemap ? null : (
              <>
                <rect
                  x={viewBounds.minX}
                  y={viewBounds.minY}
                  width={viewWidth}
                  height={viewHeight}
                  fill="#f8fafc"
                />
                <rect
                  x={viewBounds.minX}
                  y={viewBounds.minY}
                  width={viewWidth}
                  height={viewHeight}
                  fill="url(#grid)"
                />
              </>
            )}

            {visibleBasemap ? (
              <image
                href={visibleBasemap.overlay.url}
                x={visibleBasemap.bounds.minX}
                y={visibleBasemap.bounds.minY}
                width={visibleBasemap.bounds.maxX - visibleBasemap.bounds.minX}
                height={visibleBasemap.bounds.maxY - visibleBasemap.bounds.minY}
                transform={basemapTransform(
                  viewDirection,
                  visibleBasemap.bounds,
                  visibleBasemap.overlay.rotationDeg ?? 0,
                  visibleBasemap.overlay.flipX,
                  visibleBasemap.overlay.flipY,
                )}
                preserveAspectRatio={visibleBasemap.overlay.preserveAspectRatio ?? "none"}
                opacity={visibleBasemap.overlay.opacity ?? 0.42}
              />
            ) : null}

            {layers.regions
              ? catalog.regions.flatMap((region) => {
                  const color = getRegionColor(region.label);
                  return makeViewRegionPolygons(region, viewDirection).map((points, index) => (
                    <polygon
                      key={`${region.region_id}-${index}`}
                      points={points}
                      fill={color}
                      fillOpacity="0.16"
                      stroke={color}
                      strokeWidth="0.24"
                      vectorEffect="non-scaling-stroke"
                    />
                  ));
                })
              : null}

            {layers.graph
              ? catalog.connectivity.edges.map((edge) => {
                  const from = catalog.regions.find((region) => region.region_id === edge.from);
                  const to = catalog.regions.find((region) => region.region_id === edge.to);
                  if (!from || !to) {
                    return null;
                  }

                  return (
                    <line
                      key={`${edge.from}-${edge.to}`}
                      x1={orientPoint(from.centroid, viewDirection)[0]}
                      y1={orientPoint(from.centroid, viewDirection)[1]}
                      x2={orientPoint(to.centroid, viewDirection)[0]}
                      y2={orientPoint(to.centroid, viewDirection)[1]}
                      stroke="#334155"
                      strokeDasharray="1.2 1"
                      strokeOpacity="0.55"
                      strokeWidth="0.28"
                      vectorEffect="non-scaling-stroke"
                    />
                  );
                })
              : null}

            {layers.paths
              ? paths.slice(0, 24).map((path) => (
                  <polyline
                    key={path.path_id}
                    points={path.waypoints.map((point) => toPoint(point, viewDirection)).join(" ")}
                    fill="none"
                    stroke="#0891b2"
                    strokeOpacity="0.28"
                    strokeWidth="0.42"
                    vectorEffect="non-scaling-stroke"
                  />
                ))
              : null}

            {layers.paths && selected ? (
              <polyline
                points={selected.waypoints.map((point) => toPoint(point, viewDirection)).join(" ")}
                fill="none"
                stroke="#0f766e"
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth="0.9"
                vectorEffect="non-scaling-stroke"
                filter="url(#pathGlow)"
              />
            ) : null}

            {layers.markers && selected ? (
              <>
                <circle
                  cx={orientPoint(selected.start, viewDirection)[0]}
                  cy={orientPoint(selected.start, viewDirection)[1]}
                  r="0.7"
                  fill="#16a34a"
                />
                <circle
                  cx={orientPoint(selected.goal, viewDirection)[0]}
                  cy={orientPoint(selected.goal, viewDirection)[1]}
                  r="0.7"
                  fill="#dc2626"
                />
              </>
            ) : null}

            {layers.markers
              ? catalog.entrance_points?.map((entrance) => (
                  <rect
                    key={entrance.entrance_id}
                    x={orientPoint(entrance.point, viewDirection)[0] - 0.55}
                    y={orientPoint(entrance.point, viewDirection)[1] - 0.55}
                    width="1.1"
                    height="1.1"
                    fill="#2563eb"
                    stroke="#ffffff"
                    strokeWidth="0.18"
                    transform={`rotate(45 ${orientPoint(entrance.point, viewDirection)[0]} ${orientPoint(entrance.point, viewDirection)[1]})`}
                    vectorEffect="non-scaling-stroke"
                  />
                ))
              : null}

            {layers.markers
              ? catalog.connectivity.isolated_regions.map((regionId) => {
                  const region = catalog.regions.find((item) => item.region_id === regionId);
                  if (!region) {
                    return null;
                  }
                  const center = orientPoint(regionCenter(region), viewDirection);
                  return (
                    <g key={regionId}>
                      <circle cx={center[0]} cy={center[1]} r="0.85" fill="#f59e0b" />
                      <line
                        x1={center[0] - 0.45}
                        y1={center[1] - 0.45}
                        x2={center[0] + 0.45}
                        y2={center[1] + 0.45}
                        stroke="#7c2d12"
                        strokeWidth="0.18"
                        vectorEffect="non-scaling-stroke"
                      />
                      <line
                        x1={center[0] - 0.45}
                        y1={center[1] + 0.45}
                        x2={center[0] + 0.45}
                        y2={center[1] - 0.45}
                        stroke="#7c2d12"
                        strokeWidth="0.18"
                        vectorEffect="non-scaling-stroke"
                      />
                    </g>
                  );
                })
              : null}
          </g>
        </svg>
      </div>

      <div className="map-footer">
        {selected ? (
          <>
            <span>{formatLabel(selected.task_family)}</span>
            <span>{formatLabel(selected.task_subtype)}</span>
            <span>{formatLabel(selected.difficulty)}</span>
          </>
        ) : (
          <span>No paths</span>
        )}
        {catalog.connectivity.isolated_regions.length > 0 ? (
          <span className="warning-pill">
            <AlertTriangle size={14} aria-hidden="true" />
            {catalog.connectivity.isolated_regions.length} isolated
          </span>
        ) : null}
      </div>
    </section>
  );
}
