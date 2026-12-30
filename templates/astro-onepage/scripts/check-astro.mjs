// Parse-check .astro files before an edit is written: exits 1 and prints errors if any file fails.
// Uses the same compiler as `astro build` (a dependency of astro).
import { readFileSync } from "node:fs";
import { transform } from "@astrojs/compiler-rs";

let failed = false;
for (const file of process.argv.slice(2)) {
  let diagnostics;
  try {
    ({ diagnostics } = transform(readFileSync(file, "utf8"), { filename: file }));
  } catch (e) {
    diagnostics = [{ severity: "error", text: String(e?.message ?? e) }];
  }
  for (const d of diagnostics.filter((d) => d.severity === "error")) {
    failed = true;
    console.log(`${file}: ${d.text}`);
  }
}
process.exit(failed ? 1 : 0);
