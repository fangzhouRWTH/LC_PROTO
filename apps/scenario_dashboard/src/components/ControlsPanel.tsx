import { useState } from "react";
import { ChevronDown, ChevronRight, RotateCcw, Save } from "lucide-react";
import type {
  BasemapAdjustmentState,
  LayerState,
  PlannerMode,
  RouteComplexityFilter,
  RouteLengthFilter,
  RouteSortMode,
  ScenarioConfigState,
  SceneOption,
} from "../types";
import { formatLabel } from "../lib/catalog";

type NestedConfigKey = Exclude<keyof ScenarioConfigState, "sceneId" | "plannerMode" | "areaLabels">;

function scenePlannerModes(scene: SceneOption): PlannerMode[] {
  const availableModes =
    scene.catalogLoaders ??
    scene.catalogs ??
    (scene.catalogLoader || scene.catalog ? { preview: true } : {});
  const modes = Object.keys(availableModes) as PlannerMode[];
  return modes.length ? modes : ["preview"];
}

type ControlsPanelProps = {
  config: ScenarioConfigState;
  scenes: SceneOption[];
  families: string[];
  subtypes: string[];
  difficulties: string[];
  areaLabels: string[];
  layers: LayerState;
  basemapAvailable: boolean;
  basemapAdjustment: BasemapAdjustmentState;
  basemapSaveStatus: "idle" | "saving" | "project" | "local";
  onBasemapAdjustmentChange: (next: BasemapAdjustmentState) => void;
  onBasemapAdjustmentSave: () => void;
  onBasemapAdjustmentReset: () => void;
  onConfigChange: (next: ScenarioConfigState) => void;
  onLayerChange: (next: LayerState) => void;
  onReset: () => void;
};

const routeLengthOptions: Array<{ value: RouteLengthFilter; label: string }> = [
  { value: "all", label: "All lengths" },
  { value: "short", label: "Short" },
  { value: "medium", label: "Medium" },
  { value: "long", label: "Long" },
  { value: "ultra", label: "Ultra long" },
];

const routeComplexityOptions: Array<{ value: RouteComplexityFilter; label: string }> = [
  { value: "all", label: "All complexity" },
  { value: "simple", label: "Simple" },
  { value: "mixed", label: "Mixed" },
  { value: "complex", label: "Complex" },
];

const routeSortOptions: Array<{ value: RouteSortMode; label: string }> = [
  { value: "longest", label: "Longest first" },
  { value: "complexity", label: "Most complex" },
  { value: "difficulty", label: "Hardest first" },
  { value: "shortest", label: "Shortest first" },
  { value: "catalog", label: "Catalog order" },
];

const weatherConditionOptions = [
  { value: "clear", label: "Clear" },
  { value: "overcast", label: "Overcast" },
  { value: "light_rain", label: "Light rain" },
  { value: "heavy_rain", label: "Heavy rain" },
  { value: "fog", label: "Fog" },
];

function numberValue(value: number): string {
  return Number.isFinite(value) ? String(value) : "0";
}

export function ControlsPanel({
  config,
  scenes,
  families,
  subtypes,
  difficulties,
  areaLabels,
  layers,
  basemapAvailable,
  basemapAdjustment,
  basemapSaveStatus,
  onBasemapAdjustmentChange,
  onBasemapAdjustmentSave,
  onBasemapAdjustmentReset,
  onConfigChange,
  onLayerChange,
  onReset,
}: ControlsPanelProps) {
  const currentScene = scenes.find((scene) => scene.id === config.sceneId) ?? scenes[0];
  const plannerModes = scenePlannerModes(currentScene);
  const activeAreaLabels = config.areaLabels ?? [];
  const selectedAreaLabels = new Set(activeAreaLabels);
  const [basemapCalibrationOpen, setBasemapCalibrationOpen] = useState(false);
  const basemapSaveLabel =
    basemapSaveStatus === "saving"
      ? "Saving"
      : basemapSaveStatus === "project"
        ? "Saved"
        : basemapSaveStatus === "local"
          ? "Local"
          : "Save";

  const update = <Key extends keyof ScenarioConfigState>(
    key: Key,
    value: ScenarioConfigState[Key],
  ) => onConfigChange({ ...config, [key]: value });

  const updateNested = <Key extends NestedConfigKey, InnerKey extends keyof ScenarioConfigState[Key]>(
    key: Key,
    innerKey: InnerKey,
    value: ScenarioConfigState[Key][InnerKey],
  ) => {
    update(key, { ...config[key], [innerKey]: value });
  };

  const toggleAreaLabel = (label: string) => {
    if (activeAreaLabels.length === 0) {
      update("areaLabels", [label]);
      return;
    }

    const nextLabels = selectedAreaLabels.has(label)
      ? activeAreaLabels.filter((item) => item !== label)
      : [...activeAreaLabels, label];
    update("areaLabels", nextLabels.sort((a, b) => a.localeCompare(b)));
  };

  const updateBasemapAdjustment = (patch: Partial<BasemapAdjustmentState>) => {
    onBasemapAdjustmentChange({ ...basemapAdjustment, ...patch });
  };

  return (
    <aside className="controls-panel" aria-label="Scenario controls">
      <div className="panel-heading">
        <div>
          <p className="eyebrow">Scenario Platform</p>
          <h1>Scenario Workbench</h1>
        </div>
        <button className="icon-button" type="button" onClick={onReset} title="Reset config">
          <RotateCcw size={16} aria-hidden="true" />
        </button>
      </div>

      <section className="control-section">
        <label className="field-label" htmlFor="scene-select">
          Route Catalog
        </label>
        <select
          id="scene-select"
          value={config.sceneId}
          onChange={(event) => {
            const nextScene = scenes.find((scene) => scene.id === event.target.value) ?? scenes[0];
            const nextModes = scenePlannerModes(nextScene);
            onConfigChange({
              ...config,
              sceneId: event.target.value,
              plannerMode: nextModes.includes(config.plannerMode) ? config.plannerMode : nextModes[0],
              areaLabels: [],
            });
          }}
        >
          {scenes.map((scene) => (
            <option key={scene.id} value={scene.id}>
              {scene.name}
            </option>
          ))}
        </select>
        <label className="single-field">
          <span>Planner Mode</span>
          <select
            value={plannerModes.includes(config.plannerMode) ? config.plannerMode : plannerModes[0]}
            onChange={(event) => update("plannerMode", event.target.value as PlannerMode)}
          >
            {plannerModes.map((mode) => (
              <option key={mode} value={mode}>
                {formatLabel(mode)}
              </option>
            ))}
          </select>
        </label>
        <div className="field-grid two route-filter-grid">
          <label>
            <span>Length</span>
            <select
              value={config.robot.routeLength ?? "all"}
              onChange={(event) =>
                updateNested("robot", "routeLength", event.target.value as RouteLengthFilter)
              }
            >
              {routeLengthOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Complexity</span>
            <select
              value={config.robot.complexity ?? "all"}
              onChange={(event) =>
                updateNested("robot", "complexity", event.target.value as RouteComplexityFilter)
              }
            >
              {routeComplexityOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Sort</span>
            <select
              value={config.robot.sortBy ?? "longest"}
              onChange={(event) =>
                updateNested("robot", "sortBy", event.target.value as RouteSortMode)
              }
            >
              {routeSortOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Visible</span>
            <input
              type="number"
              min={0}
              value={numberValue(config.robot.requestedCount)}
              onChange={(event) =>
                updateNested("robot", "requestedCount", Number(event.target.value))
              }
            />
          </label>
        </div>
        <div className="field-label area-label-title">Area Labels</div>
        <div className="area-label-grid">
          <label className="check-row">
            <input
              type="checkbox"
              checked={activeAreaLabels.length === 0}
              onChange={() => update("areaLabels", [] as string[])}
            />
            <span>All areas</span>
          </label>
          {areaLabels.map((label) => (
            <label className="check-row" key={label}>
              <input
                type="checkbox"
                checked={selectedAreaLabels.has(label)}
                onChange={() => toggleAreaLabel(label)}
              />
              <span>{formatLabel(label)}</span>
            </label>
          ))}
        </div>
      </section>

      <section className="control-section">
        <div className="section-title">People</div>
        <div className="field-grid three">
          <label>
            <span>Count</span>
            <input
              type="number"
              min={0}
              value={numberValue(config.people.count)}
              onChange={(event) =>
                updateNested("people", "count", Number(event.target.value))
              }
            />
          </label>
          <label>
            <span>Min m/s</span>
            <input
              type="number"
              min={0}
              step={0.1}
              value={numberValue(config.people.minSpeed)}
              onChange={(event) =>
                updateNested("people", "minSpeed", Number(event.target.value))
              }
            />
          </label>
          <label>
            <span>Max m/s</span>
            <input
              type="number"
              min={0}
              step={0.1}
              value={numberValue(config.people.maxSpeed)}
              onChange={(event) =>
                updateNested("people", "maxSpeed", Number(event.target.value))
              }
            />
          </label>
        </div>
        <label className="single-field">
          <span>Seed</span>
          <input
            type="number"
            value={numberValue(config.people.seed)}
            onChange={(event) => updateNested("people", "seed", Number(event.target.value))}
          />
        </label>
      </section>

      <section className="control-section">
        <div className="section-title">Vehicles</div>
        <div className="field-grid three">
          <label>
            <span>Count</span>
            <input
              type="number"
              min={0}
              value={numberValue(config.vehicles.count)}
              onChange={(event) =>
                updateNested("vehicles", "count", Number(event.target.value))
              }
            />
          </label>
          <label>
            <span>Min m/s</span>
            <input
              type="number"
              min={0}
              step={0.1}
              value={numberValue(config.vehicles.minSpeed)}
              onChange={(event) =>
                updateNested("vehicles", "minSpeed", Number(event.target.value))
              }
            />
          </label>
          <label>
            <span>Max m/s</span>
            <input
              type="number"
              min={0}
              step={0.1}
              value={numberValue(config.vehicles.maxSpeed)}
              onChange={(event) =>
                updateNested("vehicles", "maxSpeed", Number(event.target.value))
              }
            />
          </label>
        </div>
        <label className="single-field">
          <span>Seed</span>
          <input
            type="number"
            value={numberValue(config.vehicles.seed)}
            onChange={(event) =>
              updateNested("vehicles", "seed", Number(event.target.value))
            }
          />
        </label>
      </section>

      <section className="control-section">
        <div className="section-title">Robot</div>
        <div className="field-grid two">
          <label>
            <span>Type</span>
            <select
              value={config.robot.type ?? "GO2"}
              onChange={(event) => updateNested("robot", "type", event.target.value)}
            >
              <option value="GO2">GO2</option>
            </select>
          </label>
          <label>
            <span>Difficulty</span>
            <select
              value={config.robot.difficulty ?? "all"}
              onChange={(event) =>
                updateNested("robot", "difficulty", event.target.value)
              }
            >
              <option value="all">All</option>
              {difficulties.map((difficulty) => (
                <option key={difficulty} value={difficulty}>
                  {formatLabel(difficulty)}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Family</span>
            <select
              value={config.robot.taskFamily ?? "all"}
              onChange={(event) =>
                updateNested("robot", "taskFamily", event.target.value)
              }
            >
              <option value="all">All</option>
              {families.map((family) => (
                <option key={family} value={family}>
                  {formatLabel(family)}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Subtype</span>
            <select
              value={config.robot.taskSubtype ?? "all"}
              onChange={(event) =>
                updateNested("robot", "taskSubtype", event.target.value)
              }
            >
              <option value="all">All</option>
              {subtypes.map((subtype) => (
                <option key={subtype} value={subtype}>
                  {formatLabel(subtype)}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Seed</span>
            <input
              type="number"
              value={numberValue(config.robot.seed)}
              onChange={(event) => updateNested("robot", "seed", Number(event.target.value))}
            />
          </label>
        </div>
      </section>

      <section className="control-section">
        <div className="section-title">Static Layout</div>
        <label className="single-field">
          <span>Seed</span>
          <input
            type="number"
            value={numberValue(config.staticLayout.seed)}
            onChange={(event) => updateNested("staticLayout", "seed", Number(event.target.value))}
          />
        </label>
      </section>

      <section className="control-section">
        <div className="section-title">Weather</div>
        <div className="field-grid two">
          <label>
            <span>Condition</span>
            <select
              value={config.weather.condition ?? "clear"}
              onChange={(event) => updateNested("weather", "condition", event.target.value)}
            >
              {weatherConditionOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Date</span>
            <input
              type="date"
              value={config.weather.date ?? ""}
              onChange={(event) => updateNested("weather", "date", event.target.value)}
            />
          </label>
          <label>
            <span>Time</span>
            <input
              type="time"
              value={config.weather.time ?? ""}
              onChange={(event) => updateNested("weather", "time", event.target.value)}
            />
          </label>
          <label>
            <span>Location</span>
            <input
              type="text"
              value={config.weather.location ?? ""}
              onChange={(event) => updateNested("weather", "location", event.target.value)}
            />
          </label>
        </div>
      </section>

      {basemapAvailable ? (
        <section className="control-section">
          <div className="section-title-row">
            <button
              className="icon-button compact"
              type="button"
              onClick={() => setBasemapCalibrationOpen((open) => !open)}
              title={
                basemapCalibrationOpen
                  ? "Collapse basemap calibration"
                  : "Expand basemap calibration"
              }
            >
              {basemapCalibrationOpen ? (
                <ChevronDown size={14} aria-hidden="true" />
              ) : (
                <ChevronRight size={14} aria-hidden="true" />
              )}
            </button>
            <div className="section-title">Basemap Calibration</div>
            <div className="section-actions">
              <button
                className="text-icon-button compact"
                type="button"
                onClick={onBasemapAdjustmentSave}
                disabled={basemapSaveStatus === "saving"}
                title={
                  basemapSaveStatus === "project"
                    ? "Saved to project calibration"
                    : basemapSaveStatus === "local"
                      ? "Saved in this browser only"
                      : "Save basemap calibration"
                }
              >
                <Save size={14} aria-hidden="true" />
                <span>{basemapSaveLabel}</span>
              </button>
              <button
                className="icon-button compact"
                type="button"
                onClick={onBasemapAdjustmentReset}
                title="Reset basemap calibration"
              >
                <RotateCcw size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
          {basemapCalibrationOpen ? (
            <>
              <div className="layer-grid">
                <label className="check-row">
                  <input
                    type="checkbox"
                    checked={basemapAdjustment.flipX}
                    onChange={(event) => updateBasemapAdjustment({ flipX: event.target.checked })}
                  />
                  <span>Flip X</span>
                </label>
                <label className="check-row">
                  <input
                    type="checkbox"
                    checked={basemapAdjustment.flipY}
                    onChange={(event) => updateBasemapAdjustment({ flipY: event.target.checked })}
                  />
                  <span>Flip Y</span>
                </label>
              </div>
              <div className="field-grid two basemap-adjust-grid">
                <label>
                  <span>Offset X</span>
                  <input
                    type="number"
                    step={0.5}
                    value={numberValue(basemapAdjustment.offsetX)}
                    onChange={(event) =>
                      updateBasemapAdjustment({ offsetX: Number(event.target.value) })
                    }
                  />
                </label>
                <label>
                  <span>Offset Y</span>
                  <input
                    type="number"
                    step={0.5}
                    value={numberValue(basemapAdjustment.offsetY)}
                    onChange={(event) =>
                      updateBasemapAdjustment({ offsetY: Number(event.target.value) })
                    }
                  />
                </label>
                <label>
                  <span>Scale X</span>
                  <input
                    type="number"
                    min={0.01}
                    step={0.01}
                    value={numberValue(basemapAdjustment.scaleX)}
                    onChange={(event) =>
                      updateBasemapAdjustment({ scaleX: Number(event.target.value) })
                    }
                  />
                </label>
                <label>
                  <span>Scale Y</span>
                  <input
                    type="number"
                    min={0.01}
                    step={0.01}
                    value={numberValue(basemapAdjustment.scaleY)}
                    onChange={(event) =>
                      updateBasemapAdjustment({ scaleY: Number(event.target.value) })
                    }
                  />
                </label>
                <label>
                  <span>Rotation</span>
                  <input
                    type="number"
                    step={0.25}
                    value={numberValue(basemapAdjustment.rotationDeg)}
                    onChange={(event) =>
                      updateBasemapAdjustment({ rotationDeg: Number(event.target.value) })
                    }
                  />
                </label>
                <label>
                  <span>Opacity</span>
                  <input
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={numberValue(basemapAdjustment.opacity)}
                    onChange={(event) =>
                      updateBasemapAdjustment({ opacity: Number(event.target.value) })
                    }
                  />
                </label>
              </div>
            </>
          ) : null}
        </section>
      ) : null}

      <section className="control-section">
        <div className="section-title">Layers</div>
        <div className="layer-grid">
          {Object.entries(layers).map(([key, enabled]) => (
            <label className="check-row" key={key}>
              <input
                type="checkbox"
                checked={enabled}
                onChange={(event) =>
                  onLayerChange({ ...layers, [key]: event.target.checked })
                }
              />
              <span>{formatLabel(key)}</span>
            </label>
          ))}
        </div>
      </section>
    </aside>
  );
}
