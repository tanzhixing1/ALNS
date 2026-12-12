import fs from "node:fs/promises";
import { Workbook } from "@oai/artifact-tool";

const base = new URL("./", import.meta.url);
const specs = [
  ["06a_action_runtime_breakdown.csv", "Action", 49],
  ["07a_regret_runtime_breakdown.csv", "Regret", 13],
  ["09a_iteration_runtime_comparison.csv", "Comparison", 4],
];

for (const [file, sheet, expectedRows] of specs) {
  const csvText = await fs.readFile(new URL(file, base), "utf8");
  const actualRows = csvText.trim().split(/\r?\n/).length;
  if (actualRows !== expectedRows) {
    throw new Error(`${file}: ${actualRows} rows, expected ${expectedRows}`);
  }
  const workbook = await Workbook.fromCSV(csvText, { sheetName: sheet });
  const inspected = await workbook.inspect({
    kind: "table",
    range: `${sheet}!A1:Z6`,
    include: "values",
    tableMaxRows: 6,
    tableMaxCols: 26,
    maxChars: 1800,
  });
  console.log(
    JSON.stringify({
      file,
      rows: actualRows,
      inspect: inspected.ndjson.slice(0, 700),
    }),
  );
}
