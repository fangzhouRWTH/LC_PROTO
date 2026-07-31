import { useMemo } from "react";
import { ListFilter, Route } from "lucide-react";
import type { TrainingCatalog, TrainingPath } from "../types";
import {
  formatLabel,
  getPathComplexityStats,
  makeRegionLabelLookup,
  summarizeMeters,
} from "../lib/catalog";

type TaskListProps = {
  catalog: TrainingCatalog;
  paths: TrainingPath[];
  selectedPathId?: string;
  onSelectPath: (pathId: string) => void;
};

export function TaskList({ catalog, paths, selectedPathId, onSelectPath }: TaskListProps) {
  const regionLabels = useMemo(() => makeRegionLabelLookup(catalog), [catalog]);

  return (
    <section className="task-panel" aria-label="Robot training paths">
      <div className="task-heading">
        <div>
          <p className="eyebrow">Robot Tasks</p>
          <h2>Training Catalog</h2>
        </div>
        <div className="task-count">
          <ListFilter size={16} aria-hidden="true" />
          <span>{paths.length}</span>
        </div>
      </div>

      <div className="task-list">
        {paths.map((path) => {
          const complexity = getPathComplexityStats(path, regionLabels);

          return (
            <button
              key={path.path_id}
              className={`task-row ${path.path_id === selectedPathId ? "active" : ""}`}
              type="button"
              onClick={() => onSelectPath(path.path_id)}
            >
              <Route size={16} aria-hidden="true" />
              <span className="task-main">
                <strong>{formatLabel(path.task_subtype)}</strong>
                <small>{path.source_regions.join(" -> ")}</small>
              </span>
              <span className="task-tags">
                <span>{formatLabel(path.difficulty)}</span>
                <span>{summarizeMeters(path.expected_length_m)}</span>
                <span>{complexity.distinctLabelCount} types</span>
                <span>{complexity.regionCount} regions</span>
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
