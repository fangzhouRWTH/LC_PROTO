import { useEffect, useMemo, useState } from "react";
import { ControlsPanel } from "./components/ControlsPanel";
import { MapPreview } from "./components/MapPreview";
import { StatsPanel } from "./components/StatsPanel";
import { TaskList } from "./components/TaskList";
import projectBasemapCalibrations from "./data/basemapCalibrations.json";
import { sceneOptions } from "./data/mockScenes";
import {
  clampCount,
  getPathComplexityStats,
  makeRegionLabelLookup,
  uniqueSorted,
} from "./lib/catalog";
import type {
  BasemapAdjustmentState,
  BasemapBounds,
  BasemapOverlay,
  LayerState,
  PlannerMode,
  RouteComplexityFilter,
  RouteLengthFilter,
  RouteSortMode,
  ScenarioConfigState,
  SceneOption,
  TrainingCatalog,
  TrainingPath,
} from "./types";

const initialConfig: ScenarioConfigState = {
  sceneId: sceneOptions[0].id,
  plannerMode: "preview",
  areaLabels: [],
  people: {
    count: 24,
    minSpeed: 0.8,
    maxSpeed: 1.6,
    seed: 101,
  },
  vehicles: {
    count: 6,
    minSpeed: 2.5,
    maxSpeed: 8,
    seed: 202,
  },
  robot: {
    type: "GO2",
    taskFamily: "all",
    taskSubtype: "all",
    difficulty: "all",
    routeLength: "all",
    complexity: "all",
    sortBy: "longest",
    requestedCount: 96,
    seed: 303,
  },
  staticLayout: {
    seed: 404,
  },
  weather: {
    condition: "clear",
    date: "2026-06-25",
    time: "09:00",
    location: "Hong Kong",
  },
};

const initialLayers: LayerState = {
  basemap: true,
  regions: true,
  graph: true,
  paths: true,
  markers: true,
};

function makeEmptyCatalog(blockId = "Loading"): TrainingCatalog {
  return {
    schema_version: "simworld.training_catalog.v0",
    robot_type: "GO2",
    block_id: blockId,
    source_scene_usd: "",
    planner_mode: "preview",
    route_kind: "empty",
    generator: {
      name: "dashboard.empty_catalog",
      version: "0.0.0",
      assumptions: [],
      parameters: {},
      warnings: [],
    },
    summary: {
      total: 0,
      region_count: 0,
      by_task_family: {},
      by_task_subtype: {},
      by_difficulty: {},
      by_region_label: {},
    },
    connectivity: {
      edge_count: 0,
      isolated_regions: [],
      edges: [],
    },
    regions: [],
    paths: [],
  };
}

function getScenePlannerModes(scene: SceneOption): PlannerMode[] {
  const availableModes =
    scene.catalogLoaders ??
    scene.catalogs ??
    (scene.catalogLoader || scene.catalog ? { preview: true } : {});
  const modes = Object.keys(availableModes) as PlannerMode[];
  return modes.length ? modes : ["preview"];
}

function getActivePlannerMode(scene: SceneOption, mode: PlannerMode): PlannerMode {
  const modes = getScenePlannerModes(scene);
  return modes.includes(mode) ? mode : modes[0];
}

const catalogCache = new Map<string, Promise<TrainingCatalog>>();

function loadSceneCatalog(scene: SceneOption, mode: PlannerMode): Promise<TrainingCatalog> {
  const activeMode = getActivePlannerMode(scene, mode);
  const cacheKey = `${scene.id}:${activeMode}`;
  const cached = catalogCache.get(cacheKey);
  if (cached) {
    return cached;
  }

  const staticCatalog = scene.catalogs?.[activeMode] ?? (activeMode === "preview" ? scene.catalog : undefined);
  const loader = scene.catalogLoaders?.[activeMode] ?? (activeMode === "preview" ? scene.catalogLoader : undefined);
  const request = staticCatalog
    ? Promise.resolve(staticCatalog)
    : loader
      ? loader()
      : Promise.reject(new Error(`No catalog loader for ${scene.id}:${activeMode}`));

  catalogCache.set(cacheKey, request);
  return request;
}

const MAX_VISIBLE_PATHS = 5000;
const LENGTH_BREAKPOINTS = {
  short: 0.33,
  medium: 0.66,
  long: 0.9,
};
const DIFFICULTY_SCORE: Record<string, number> = {
  easy: 1,
  medium: 2,
  hard: 3,
};

type LengthBreakpoints = {
  shortMax: number;
  mediumMax: number;
  longMax: number;
};

function quantile(sortedValues: number[], ratio: number): number {
  if (sortedValues.length === 0) {
    return 0;
  }

  const index = Math.min(
    sortedValues.length - 1,
    Math.max(0, Math.floor((sortedValues.length - 1) * ratio)),
  );
  return sortedValues[index];
}

function makeLengthBreakpoints(paths: TrainingPath[]): LengthBreakpoints {
  const lengths = paths.map((path) => path.expected_length_m).sort((a, b) => a - b);

  return {
    shortMax: quantile(lengths, LENGTH_BREAKPOINTS.short),
    mediumMax: quantile(lengths, LENGTH_BREAKPOINTS.medium),
    longMax: quantile(lengths, LENGTH_BREAKPOINTS.long),
  };
}

function pathMatchesLength(
  path: TrainingPath,
  routeLength: RouteLengthFilter,
  breakpoints: LengthBreakpoints,
): boolean {
  const length = path.expected_length_m;

  if (routeLength === "all") {
    return true;
  }

  if (routeLength === "short") {
    return length <= breakpoints.shortMax;
  }

  if (routeLength === "medium") {
    return length > breakpoints.shortMax && length <= breakpoints.mediumMax;
  }

  if (routeLength === "long") {
    return length > breakpoints.mediumMax && length <= breakpoints.longMax;
  }

  return length > breakpoints.longMax;
}

function pathMatchesComplexity(
  path: TrainingPath,
  complexity: RouteComplexityFilter,
  regionLabels: Map<string, string>,
): boolean {
  if (complexity === "all") {
    return true;
  }

  const stats = getPathComplexityStats(path, regionLabels);
  const isSimple = stats.distinctLabelCount <= 1 && stats.regionCount <= 2;
  const isMixed = !isSimple && stats.distinctLabelCount <= 3 && stats.regionCount <= 5;

  if (complexity === "simple") {
    return isSimple;
  }

  if (complexity === "mixed") {
    return isMixed;
  }

  return !isSimple && !isMixed;
}

function pathMatchesAreaLabels(
  path: TrainingPath,
  requiredAreaLabels: string[],
  regionLabels: Map<string, string>,
): boolean {
  if (requiredAreaLabels.length === 0) {
    return true;
  }

  const pathLabels = new Set(
    path.source_regions.map((regionId) => regionLabels.get(regionId) ?? regionId),
  );
  return requiredAreaLabels.every((label) => pathLabels.has(label));
}

function sortPaths(
  paths: TrainingPath[],
  sortBy: RouteSortMode,
  regionLabels: Map<string, string>,
): TrainingPath[] {
  if (sortBy === "catalog") {
    return paths;
  }

  const originalOrder = new Map(paths.map((path, index) => [path.path_id, index]));
  const stableTieBreak = (a: TrainingPath, b: TrainingPath) =>
    (originalOrder.get(a.path_id) ?? 0) - (originalOrder.get(b.path_id) ?? 0);
  const sorted = [...paths];

  sorted.sort((a, b) => {
    if (sortBy === "longest") {
      return b.expected_length_m - a.expected_length_m || stableTieBreak(a, b);
    }

    if (sortBy === "shortest") {
      return a.expected_length_m - b.expected_length_m || stableTieBreak(a, b);
    }

    if (sortBy === "complexity") {
      const aStats = getPathComplexityStats(a, regionLabels);
      const bStats = getPathComplexityStats(b, regionLabels);
      return (
        bStats.score - aStats.score ||
        b.expected_length_m - a.expected_length_m ||
        stableTieBreak(a, b)
      );
    }

    return (
      (DIFFICULTY_SCORE[b.difficulty] ?? 0) - (DIFFICULTY_SCORE[a.difficulty] ?? 0) ||
      b.expected_length_m - a.expected_length_m ||
      stableTieBreak(a, b)
    );
  });

  return sorted;
}

function filterPaths(
  paths: TrainingPath[],
  config: ScenarioConfigState,
  catalog: TrainingCatalog,
): TrainingPath[] {
  const regionLabels = makeRegionLabelLookup(catalog);
  const baseFiltered = paths.filter((path) => {
    const robotMatches = path.robot_type === config.robot.type;
    const familyMatches =
      config.robot.taskFamily === "all" || path.task_family === config.robot.taskFamily;
    const subtypeMatches =
      config.robot.taskSubtype === "all" || path.task_subtype === config.robot.taskSubtype;
    const difficultyMatches =
      config.robot.difficulty === "all" || path.difficulty === config.robot.difficulty;
    const areaLabelsMatch = pathMatchesAreaLabels(path, config.areaLabels, regionLabels);

    return robotMatches && familyMatches && subtypeMatches && difficultyMatches && areaLabelsMatch;
  });
  const lengthBreakpoints = makeLengthBreakpoints(baseFiltered);
  const filtered = baseFiltered.filter(
    (path) =>
      pathMatchesLength(path, config.robot.routeLength, lengthBreakpoints) &&
      pathMatchesComplexity(path, config.robot.complexity, regionLabels),
  );
  const sorted = sortPaths(filtered, config.robot.sortBy, regionLabels);
  const visibleLimit = config.robot.requestedCount > 0 ? config.robot.requestedCount : sorted.length;

  return sorted.slice(0, clampCount(visibleLimit, MAX_VISIBLE_PATHS));
}


const BASEMAP_ADJUSTMENT_STORAGE_KEY = "lc_proto.scenario_dashboard.basemap_adjustments.v1";

function readSavedBasemapAdjustments(): Record<string, Partial<BasemapAdjustmentState>> {
  if (typeof window === "undefined") {
    return {};
  }

  try {
    const raw = window.localStorage.getItem(BASEMAP_ADJUSTMENT_STORAGE_KEY);
    return raw ? (JSON.parse(raw) as Record<string, Partial<BasemapAdjustmentState>>) : {};
  } catch {
    return {};
  }
}

function saveLocalBasemapAdjustment(sceneId: string, adjustment: BasemapAdjustmentState) {
  if (typeof window === "undefined") {
    return;
  }

  const saved = readSavedBasemapAdjustments();
  saved[sceneId] = adjustment;
  window.localStorage.setItem(BASEMAP_ADJUSTMENT_STORAGE_KEY, JSON.stringify(saved));
}

async function saveBasemapAdjustment(
  sceneId: string,
  adjustment: BasemapAdjustmentState,
): Promise<"project" | "local"> {
  saveLocalBasemapAdjustment(sceneId, adjustment);

  if (!import.meta.env.DEV) {
    return "local";
  }

  const response = await fetch(`/api/basemap-calibrations/${encodeURIComponent(sceneId)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(adjustment),
  });
  if (!response.ok) {
    throw new Error(`Project calibration save failed (${response.status})`);
  }
  return "project";
}

const PROJECT_BASEMAP_CALIBRATIONS = projectBasemapCalibrations as Record<
  string,
  Partial<BasemapAdjustmentState>
>;

function makeDefaultBasemapAdjustment(scene: SceneOption): BasemapAdjustmentState {
  const sceneDefaults: BasemapAdjustmentState = {
    offsetX: 0,
    offsetY: 0,
    scaleX: 1,
    scaleY: 1,
    rotationDeg: scene.basemap?.rotationDeg ?? 0,
    opacity: scene.basemap?.opacity ?? 0.42,
    flipX: scene.basemap?.flipX ?? false,
    flipY: scene.basemap?.flipY ?? false,
  };

  return {
    ...sceneDefaults,
    ...PROJECT_BASEMAP_CALIBRATIONS[scene.id],
  };
}

function makeBasemapAdjustment(scene: SceneOption): BasemapAdjustmentState {
  return {
    ...makeDefaultBasemapAdjustment(scene),
    ...readSavedBasemapAdjustments()[scene.id],
  };
}

function adjustBasemapBounds(bounds: BasemapBounds, adjustment: BasemapAdjustmentState): BasemapBounds {
  const centerX = (bounds.minX + bounds.maxX) * 0.5 + adjustment.offsetX;
  const centerY = (bounds.minY + bounds.maxY) * 0.5 + adjustment.offsetY;
  const halfWidth = (bounds.maxX - bounds.minX) * Math.max(0.01, adjustment.scaleX) * 0.5;
  const halfHeight = (bounds.maxY - bounds.minY) * Math.max(0.01, adjustment.scaleY) * 0.5;

  return {
    minX: centerX - halfWidth,
    maxX: centerX + halfWidth,
    minY: centerY - halfHeight,
    maxY: centerY + halfHeight,
  };
}

function applyBasemapAdjustment(
  basemap: BasemapOverlay | undefined,
  adjustment: BasemapAdjustmentState,
): BasemapOverlay | undefined {
  if (!basemap) {
    return undefined;
  }

  return {
    ...basemap,
    bounds: basemap.bounds ? adjustBasemapBounds(basemap.bounds, adjustment) : undefined,
    opacity: adjustment.opacity,
    rotationDeg: adjustment.rotationDeg,
    flipX: adjustment.flipX,
    flipY: adjustment.flipY,
  };
}

function App() {
  const [config, setConfig] = useState<ScenarioConfigState>(initialConfig);
  const [layers, setLayers] = useState<LayerState>(initialLayers);
  const [basemapAdjustment, setBasemapAdjustment] = useState<BasemapAdjustmentState>(() =>
    makeBasemapAdjustment(sceneOptions[0]),
  );
  const [basemapSaveStatus, setBasemapSaveStatus] = useState<
    "idle" | "saving" | "project" | "local"
  >("idle");
  const [selectedPathId, setSelectedPathId] = useState<string | undefined>();
  const [catalogState, setCatalogState] = useState<{
    catalog: TrainingCatalog;
    loading: boolean;
    error?: string;
  }>(() => ({ catalog: makeEmptyCatalog(sceneOptions[0].name), loading: true }));

  const scene = useMemo(
    () => sceneOptions.find((item) => item.id === config.sceneId) ?? sceneOptions[0],
    [config.sceneId],
  );

  useEffect(() => {
    setBasemapAdjustment(makeBasemapAdjustment(scene));
    setBasemapSaveStatus("idle");
  }, [scene]);

  useEffect(() => {
    let active = true;
    setCatalogState({ catalog: makeEmptyCatalog(scene.name), loading: true });

    loadSceneCatalog(scene, config.plannerMode)
      .then((catalog) => {
        if (!active) {
          return;
        }
        setCatalogState({ catalog, loading: false });
      })
      .catch((error: unknown) => {
        if (!active) {
          return;
        }
        const message = error instanceof Error ? error.message : String(error);
        setCatalogState({ catalog: makeEmptyCatalog(scene.name), loading: false, error: message });
      });

    return () => {
      active = false;
    };
  }, [config.plannerMode, scene]);

  const catalog = catalogState.catalog;
  const allPaths = catalog.paths;
  const families = useMemo(
    () => uniqueSorted(allPaths.map((path) => path.task_family)),
    [allPaths],
  );
  const subtypes = useMemo(
    () => uniqueSorted(allPaths.map((path) => path.task_subtype)),
    [allPaths],
  );
  const difficulties = useMemo(
    () => uniqueSorted(allPaths.map((path) => path.difficulty)),
    [allPaths],
  );
  const areaLabels = useMemo(
    () => uniqueSorted(catalog.regions.map((region) => region.label)),
    [catalog],
  );

  const visiblePaths = useMemo(
    () => (catalogState.loading || catalogState.error ? [] : filterPaths(allPaths, config, catalog)),
    [allPaths, catalog, catalogState.error, catalogState.loading, config],
  );
  const sceneNotes = useMemo(
    () => [
      ...(catalogState.loading ? [`Loading ${scene.name} ${getActivePlannerMode(scene, config.plannerMode)} catalog...`] : []),
      ...(catalogState.error ? [`Catalog load failed: ${catalogState.error}`] : []),
      ...scene.notes,
      ...catalog.generator.warnings,
    ],
    [catalog.generator.warnings, catalogState.error, catalogState.loading, config.plannerMode, scene],
  );

  const selectedPath =
    visiblePaths.find((path) => path.path_id === selectedPathId) ?? visiblePaths[0];
  const adjustedBasemap = useMemo(
    () => applyBasemapAdjustment(scene.basemap, basemapAdjustment),
    [basemapAdjustment, scene.basemap],
  );

  const handleConfigChange = (next: ScenarioConfigState) => {
    setConfig(next);
    setSelectedPathId(undefined);
  };

  const handleBasemapAdjustmentChange = (next: BasemapAdjustmentState) => {
    setBasemapAdjustment(next);
    setBasemapSaveStatus("idle");
  };

  const handleBasemapAdjustmentSave = async () => {
    setBasemapSaveStatus("saving");
    try {
      const scope = await saveBasemapAdjustment(scene.id, basemapAdjustment);
      setBasemapSaveStatus(scope);
    } catch {
      setBasemapSaveStatus("local");
    }
  };

  const handleBasemapAdjustmentReset = () => {
    setBasemapAdjustment(makeDefaultBasemapAdjustment(scene));
    setBasemapSaveStatus("idle");
  };

  return (
    <main className="app-shell">
      <ControlsPanel
        config={config}
        scenes={sceneOptions}
        families={families}
        subtypes={subtypes}
        difficulties={difficulties}
        areaLabels={areaLabels}
        layers={layers}
        basemapAvailable={Boolean(scene.basemap ?? scene.basemapUrl)}
        basemapAdjustment={basemapAdjustment}
        basemapSaveStatus={basemapSaveStatus}
        onBasemapAdjustmentChange={handleBasemapAdjustmentChange}
        onBasemapAdjustmentSave={handleBasemapAdjustmentSave}
        onBasemapAdjustmentReset={handleBasemapAdjustmentReset}
        onConfigChange={handleConfigChange}
        onLayerChange={setLayers}
        onReset={() => {
          setConfig(initialConfig);
          setLayers(initialLayers);
          setBasemapAdjustment(makeDefaultBasemapAdjustment(sceneOptions[0]));
          setBasemapSaveStatus("idle");
          setSelectedPathId(undefined);
        }}
      />

      <div className="workspace">
        <MapPreview
          catalog={catalog}
          paths={visiblePaths}
          selectedPath={selectedPath}
          layers={layers}
          basemap={adjustedBasemap}
          basemapUrl={scene.basemapUrl}
        />

        <div className="lower-grid">
          <div className="left-stack">
            <StatsPanel
              catalog={catalog}
              filteredPaths={visiblePaths}
              selectedPath={selectedPath}
              config={config}
              notes={sceneNotes}
            />
          </div>
          <TaskList
            catalog={catalog}
            paths={visiblePaths}
            selectedPathId={selectedPath?.path_id}
            onSelectPath={setSelectedPathId}
          />
        </div>
      </div>
    </main>
  );
}

export default App;
