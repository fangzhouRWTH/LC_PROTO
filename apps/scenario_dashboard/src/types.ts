export type Vec3 = [number, number, number];

export type PlannerMode = "preview" | "coverage" | "sampling";

export type RouteLengthFilter = "all" | "short" | "medium" | "long" | "ultra";

export type RouteComplexityFilter = "all" | "simple" | "mixed" | "complex";

export type RouteSortMode = "catalog" | "longest" | "shortest" | "complexity" | "difficulty";

export type Region = {
  region_id: string;
  label: string;
  prim_path: string;
  mesh_path: string;
  bbox_min: Vec3;
  bbox_max: Vec3;
  centroid: Vec3;
  dimensions: Vec3;
  label_source?: string;
  polygons?: Vec3[][];
};

export type ConnectivityEdge = {
  from: string;
  to: string;
  reason: string;
  connection_point: Vec3;
};

export type TrainingPath = {
  path_id: string;
  robot_type: string;
  task_family: string;
  task_subtype: string;
  difficulty: "easy" | "medium" | "hard" | string;
  start: Vec3;
  goal: Vec3;
  waypoints: Vec3[];
  expected_length_m: number;
  source_regions: string[];
  tags: string[];
  constraints: Record<string, unknown>;
};

export type TrainingCatalog = {
  schema_version: string;
  robot_type: string;
  block_id: string;
  source_scene_usd: string;
  planner_mode?: PlannerMode;
  route_kind?: string;
  generator: {
    name: string;
    version: string;
    assumptions: string[];
    parameters: Record<string, unknown>;
    warnings: string[];
  };
  summary: {
    total: number;
    region_count: number;
    by_task_family: Record<string, number>;
    by_task_subtype: Record<string, number>;
    by_difficulty: Record<string, number>;
    by_region_label: Record<string, number>;
  };
  coverage_stats?: Record<string, unknown>;
  connectivity: {
    edge_count: number;
    isolated_regions: string[];
    edges: ConnectivityEdge[];
  };
  portal_points?: Array<{
    portal_id: string;
    regions: string[];
    point: Vec3;
    region_points?: Record<string, Vec3>;
    reason: string;
  }>;
  entrance_points?: Array<{
    entrance_id: string;
    region_id: string;
    point: Vec3;
    prim_path: string;
  }>;
  regions: Region[];
  paths: TrainingPath[];
};

export type CatalogLoader = () => Promise<TrainingCatalog>;

export type BasemapBounds = {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
};

export type BasemapOverlay = {
  url: string;
  bounds?: BasemapBounds;
  opacity?: number;
  preserveAspectRatio?: string;
  rotationDeg?: number;
  flipX?: boolean;
  flipY?: boolean;
};

export type BasemapAdjustmentState = {
  offsetX: number;
  offsetY: number;
  scaleX: number;
  scaleY: number;
  rotationDeg: number;
  opacity: number;
  flipX: boolean;
  flipY: boolean;
};

export type SceneOption = {
  id: string;
  name: string;
  source: string;
  catalog?: TrainingCatalog;
  catalogs?: Partial<Record<PlannerMode, TrainingCatalog>>;
  catalogLoader?: CatalogLoader;
  catalogLoaders?: Partial<Record<PlannerMode, CatalogLoader>>;
  basemapUrl?: string;
  basemap?: BasemapOverlay;
  notes: string[];
};

export type LayerState = {
  basemap: boolean;
  regions: boolean;
  graph: boolean;
  paths: boolean;
  markers: boolean;
};

export type ScenarioConfigState = {
  sceneId: string;
  plannerMode: PlannerMode;
  areaLabels: string[];
  people: {
    count: number;
    minSpeed: number;
    maxSpeed: number;
    seed: number;
  };
  vehicles: {
    count: number;
    minSpeed: number;
    maxSpeed: number;
    seed: number;
  };
  robot: {
    type: string;
    taskFamily: string;
    taskSubtype: string;
    difficulty: string;
    routeLength: RouteLengthFilter;
    complexity: RouteComplexityFilter;
    sortBy: RouteSortMode;
    requestedCount: number;
    seed: number;
  };
  staticLayout: {
    seed: number;
  };
  weather: {
    condition: string;
    date: string;
    time: string;
    location: string;
  };
};
