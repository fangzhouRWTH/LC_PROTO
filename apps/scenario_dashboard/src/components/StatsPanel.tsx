import { AlertTriangle } from "lucide-react";
import type { ScenarioConfigState, TrainingCatalog, TrainingPath } from "../types";
import {
  formatLabel,
  getPathComplexityStats,
  makeRegionLabelLookup,
  summarizeMeters,
} from "../lib/catalog";

type StatsPanelProps = {
  catalog: TrainingCatalog;
  filteredPaths: TrainingPath[];
  selectedPath?: TrainingPath;
  config: ScenarioConfigState;
  notes: string[];
};

type LengthBin = {
  label: string;
  count: number;
  min: number;
  max: number;
};

type CountEntry = {
  label: string;
  count: number;
  percent: number;
};

const LENGTH_BIN_COUNT = 6;
const DISTRIBUTION_LIMIT = 8;

function makeLengthBins(paths: TrainingPath[]): LengthBin[] {
  if (paths.length === 0) {
    return [];
  }

  const lengths = paths.map((path) => path.expected_length_m);
  const min = Math.min(...lengths);
  const max = Math.max(...lengths);

  if (Math.abs(max - min) < 1e-6) {
    return [{ label: summarizeMeters(min), count: paths.length, min, max }];
  }

  const step = (max - min) / LENGTH_BIN_COUNT;
  const bins = Array.from({ length: LENGTH_BIN_COUNT }, (_, index) => {
    const binMin = min + step * index;
    const binMax = index === LENGTH_BIN_COUNT - 1 ? max : min + step * (index + 1);

    return {
      label: `${summarizeMeters(binMin)}-${summarizeMeters(binMax)}`,
      count: 0,
      min: binMin,
      max: binMax,
    };
  });

  lengths.forEach((length) => {
    const index = Math.min(LENGTH_BIN_COUNT - 1, Math.floor((length - min) / step));
    bins[index].count += 1;
  });

  return bins;
}

function makeCountEntries(counts: Record<string, number>, limit = DISTRIBUTION_LIMIT): CountEntry[] {
  const total = Object.values(counts).reduce((sum, count) => sum + count, 0);
  if (total === 0) {
    return [];
  }

  return Object.entries(counts)
    .map(([label, count]) => ({ label, count, percent: (count / total) * 100 }))
    .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label))
    .slice(0, limit);
}

function countRegionLabels(catalog: TrainingCatalog): Record<string, number> {
  return catalog.regions.reduce<Record<string, number>>((counts, region) => {
    counts[region.label] = (counts[region.label] ?? 0) + 1;
    return counts;
  }, {});
}

function summarizeLengthRange(paths: TrainingPath[]): string {
  if (paths.length === 0) {
    return "0 m";
  }

  const lengths = paths.map((path) => path.expected_length_m);
  return `${summarizeMeters(Math.min(...lengths))} - ${summarizeMeters(Math.max(...lengths))}`;
}

function averageLength(paths: TrainingPath[]): string {
  if (paths.length === 0) {
    return "0 m";
  }

  const total = paths.reduce((sum, path) => sum + path.expected_length_m, 0);
  return summarizeMeters(total / paths.length);
}

function percentLabel(value: number): string {
  return `${Math.round(value)}%`;
}

function makeRouteLabel(path: TrainingPath): string {
  return `${formatLabel(path.task_subtype)} / ${formatLabel(path.difficulty)}`;
}

type DistributionListProps = {
  title: string;
  detail: string;
  entries: CountEntry[];
};

function DistributionList({ title, detail, entries }: DistributionListProps) {
  return (
    <div className="distribution-card">
      <div className="overview-section-heading">
        <span>{title}</span>
        <small>{detail}</small>
      </div>
      <div className="distribution-list">
        {entries.length > 0 ? (
          entries.map((entry) => (
            <div className="distribution-row" key={entry.label}>
              <span className="distribution-label">{formatLabel(entry.label)}</span>
              <div className="distribution-track">
                <span
                  className="distribution-fill"
                  style={{ width: `${Math.max(4, entry.percent)}%` }}
                />
              </div>
              <strong>{entry.count}</strong>
            </div>
          ))
        ) : (
          <div className="empty-overview compact">No data</div>
        )}
      </div>
    </div>
  );
}

export function StatsPanel({ catalog, filteredPaths, selectedPath, config, notes }: StatsPanelProps) {
  const lengthBins = makeLengthBins(catalog.paths);
  const maxBinCount = Math.max(1, ...lengthBins.map((bin) => bin.count));
  const coverageStats = catalog.coverage_stats ?? {};
  const graphBefore = Number(coverageStats.graph_paths_before_sampling ?? 0);
  const graphAfter = Number(coverageStats.graph_paths_after_sampling ?? 0);
  const plannerMode = catalog.planner_mode ?? "preview";
  const filterPercent = catalog.paths.length > 0 ? (filteredPaths.length / catalog.paths.length) * 100 : 0;
  const regionLabels = makeRegionLabelLookup(catalog);
  const selectedStats = selectedPath ? getPathComplexityStats(selectedPath, regionLabels) : undefined;
  const areaEntries = makeCountEntries(countRegionLabels(catalog));
  const difficultyEntries = makeCountEntries(catalog.summary.by_difficulty);
  const familyEntries = makeCountEntries(catalog.summary.by_task_family);

  return (
    <section className="stats-panel" aria-label="Catalog overview and warnings">
      <div className="stats-heading">
        <div>
          <p className="eyebrow">Catalog Overview</p>
          <h2>{formatLabel(plannerMode)}</h2>
        </div>
        <span>{filteredPaths.length} visible</span>
      </div>

      <div className="stats-scroll">
        <div className="metric-grid">
          <div className="metric">
            <span>Total Paths</span>
            <strong>{catalog.summary.total}</strong>
            <small>{config.robot.type}</small>
          </div>
          <div className="metric">
            <span>Filter Coverage</span>
            <strong>{percentLabel(filterPercent)}</strong>
            <small>{filteredPaths.length} visible</small>
          </div>
          <div className="metric">
            <span>Regions</span>
            <strong>{catalog.summary.region_count}</strong>
            <small>{catalog.connectivity.edge_count} edges</small>
          </div>
          <div className="metric">
            <span>Avg Length</span>
            <strong>{averageLength(catalog.paths)}</strong>
            <small>{summarizeLengthRange(catalog.paths)}</small>
          </div>
        </div>

        <div className="overview-section">
          <div className="overview-section-heading">
            <span>Length Distribution</span>
            <small>{catalog.paths.length} catalog paths</small>
          </div>
          <div className="length-bin-list">
            {lengthBins.length > 0 ? (
              lengthBins.map((bin) => (
                <div className="length-bin" key={`${bin.min}-${bin.max}`}>
                  <span className="length-bin-label">{bin.label}</span>
                  <div className="length-bin-track">
                    <span
                      className="length-bin-fill"
                      style={{ width: `${Math.max(3, (bin.count / maxBinCount) * 100)}%` }}
                    />
                  </div>
                  <strong>{bin.count}</strong>
                </div>
              ))
            ) : (
              <div className="empty-overview">No catalog paths loaded</div>
            )}
          </div>
        </div>

        <div className="overview-grid">
          <DistributionList
            title="Area Types"
            detail={`${catalog.regions.length} regions`}
            entries={areaEntries}
          />
          <DistributionList
            title="Difficulty"
            detail={`${catalog.paths.length} paths`}
            entries={difficultyEntries}
          />
          <DistributionList
            title="Task Families"
            detail={`${familyEntries.length} groups`}
            entries={familyEntries}
          />
        </div>

        <div className="selected-route-card">
          <div className="overview-section-heading">
            <span>Selected Route</span>
            <small>{selectedPath ? summarizeMeters(selectedPath.expected_length_m) : "none"}</small>
          </div>
          {selectedPath && selectedStats ? (
            <>
              <div className="selected-route-main">
                <strong>{makeRouteLabel(selectedPath)}</strong>
                <span>{selectedPath.path_id}</span>
              </div>
              <div className="selected-route-tags">
                <span>{selectedStats.distinctLabelCount} area types</span>
                <span>{selectedStats.regionCount} regions</span>
                <span>{selectedPath.waypoints.length} waypoints</span>
              </div>
              <div className="selected-route-path">
                {selectedStats.labels.map((label) => (
                  <span key={label}>{formatLabel(label)}</span>
                ))}
              </div>
            </>
          ) : (
            <div className="empty-overview compact">Select a route from the catalog</div>
          )}
        </div>

        {graphBefore > 0 ? (
          <div className="summary-row graph-row">
            <span>graph before <strong>{graphBefore}</strong></span>
            <span>graph after <strong>{graphAfter}</strong></span>
            <span>edges <strong>{catalog.connectivity.edge_count}</strong></span>
          </div>
        ) : null}

        {notes.length > 0 ? (
          <div className="warning-list">
            {notes.map((warning) => (
              <div key={warning} className="warning-item">
                <AlertTriangle size={15} aria-hidden="true" />
                <span>{warning}</span>
              </div>
            ))}
          </div>
        ) : null}
      </div>
    </section>
  );
}
