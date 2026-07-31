import { defineConfig } from "vite";
import type { Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { readFile, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const dashboardRoot = dirname(fileURLToPath(import.meta.url));
const basemapCalibrationPath = resolve(
  dashboardRoot,
  "src/data/basemapCalibrations.json",
);

function isBasemapAdjustment(value: unknown): boolean {
  if (!value || typeof value !== "object") {
    return false;
  }

  const adjustment = value as Record<string, unknown>;
  const numericKeys = ["offsetX", "offsetY", "scaleX", "scaleY", "rotationDeg", "opacity"];
  const booleanKeys = ["flipX", "flipY"];
  return (
    numericKeys.every(
      (key) => typeof adjustment[key] === "number" && Number.isFinite(adjustment[key]),
    ) && booleanKeys.every((key) => typeof adjustment[key] === "boolean")
  );
}

function basemapCalibrationPersistence(): Plugin {
  return {
    name: "scenario-dashboard-basemap-calibration",
    configureServer(server) {
      server.middlewares.use(async (request, response, next) => {
        const match = request.url?.match(/^\/api\/basemap-calibrations\/([^/?]+)$/);
        if (!match || request.method !== "PUT") {
          next();
          return;
        }

        try {
          const chunks: Uint8Array[] = [];
          let byteLength = 0;
          for await (const chunk of request) {
            const bytes = typeof chunk === "string" ? Buffer.from(chunk) : chunk;
            byteLength += bytes.length;
            if (byteLength > 16_384) {
              throw new Error("Calibration payload is too large");
            }
            chunks.push(bytes);
          }

          const adjustment = JSON.parse(Buffer.concat(chunks).toString("utf8")) as unknown;
          if (!isBasemapAdjustment(adjustment)) {
            throw new Error("Invalid basemap calibration payload");
          }

          const sceneId = decodeURIComponent(match[1]);
          const calibrations = JSON.parse(
            await readFile(basemapCalibrationPath, "utf8"),
          ) as Record<string, unknown>;
          calibrations[sceneId] = adjustment;
          await writeFile(
            basemapCalibrationPath,
            `${JSON.stringify(calibrations, null, 2)}\n`,
            "utf8",
          );

          response.statusCode = 200;
          response.setHeader("Content-Type", "application/json");
          response.end(JSON.stringify({ saved: true, sceneId }));
        } catch (error) {
          response.statusCode = 400;
          response.setHeader("Content-Type", "application/json");
          response.end(
            JSON.stringify({
              saved: false,
              error: error instanceof Error ? error.message : String(error),
            }),
          );
        }
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), basemapCalibrationPersistence()],
  server: {
    fs: {
      allow: ["../.."],
    },
  },
});
