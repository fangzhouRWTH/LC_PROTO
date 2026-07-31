import block0SectionBasemap from "../../../../outputs/scenario_platform/block_0/blender_section_z1p2_from_blend.png";
import block01RenderTopdown from "../../../../outputs/scenario_platform/block_01/render_topdown.png";
import minimalCatalogUrl from "../../../../outputs/scenario_platform/minimal_block/training_catalog_go2_from_usd.json?url";
import block01PreviewCatalogUrl from "../../../../outputs/scenario_platform/block_01/training_catalog_go2_preview.json?url";
import block01CoverageCatalogUrl from "../../../../outputs/scenario_platform/block_01/training_catalog_go2_coverage.json?url";
import block01SamplingCatalogUrl from "../../../../outputs/scenario_platform/block_01/training_catalog_go2_sampling.json?url";
import type { CatalogLoader, SceneOption, TrainingCatalog } from "../types";

function catalogLoader(url: string): CatalogLoader {
  return async () => {
    const response = await fetch(url);
    if (!response.ok) {
      throw new Error(`Catalog request failed (${response.status}): ${url}`);
    }
    return (await response.json()) as TrainingCatalog;
  };
}

const loadMinimalCatalog = catalogLoader(minimalCatalogUrl);
const loadBlock01PreviewCatalog = catalogLoader(block01PreviewCatalogUrl);
const loadBlock01CoverageCatalog = catalogLoader(block01CoverageCatalogUrl);
const loadBlock01SamplingCatalog = catalogLoader(block01SamplingCatalogUrl);

export const sceneOptions: SceneOption[] = [
  {
    id: "block_test_minimal",
    name: "Block_Test_Minimal",
    source: "minimal_training_block.usd",
    catalogLoader: loadMinimalCatalog,
    notes: [],
  },
  {
    id: "block_0_mock",
    name: "Block_0",
    source: "blender_section_z1p2_from_blend.png",
    catalogLoader: loadMinimalCatalog,
    basemapUrl: block0SectionBasemap,
    basemap: {
      url: block0SectionBasemap,
      opacity: 0.42,
      preserveAspectRatio: "xMidYMid slice",
    },
    notes: [
      "Block_0 basemap is wired as a preview overlay while real TaskRegions are pending.",
    ],
  },
  {
    id: "block_01_test",
    name: "Block_01 Test",
    source: "assets/blocks/test/block_01.usd",
    catalogLoader: loadBlock01PreviewCatalog,
    catalogLoaders: {
      preview: loadBlock01PreviewCatalog,
      coverage: loadBlock01CoverageCatalog,
      sampling: loadBlock01SamplingCatalog,
    },
    basemap: {
      url: block01RenderTopdown,
      bounds: {
        minX: 3.75,
        minY: -144.9069,
        maxX: 185.3,
        maxY: -24.2172,
      },
      opacity: 0.62,
      preserveAspectRatio: "none",
      flipX: true,
    },
    notes: [
      "Region labels are parsed from region_<label> prim names in block_01.usd.",
      "Catalog JSON is loaded on demand by planner mode.",
    ],
  },
];
