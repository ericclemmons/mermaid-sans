import { defineConfig } from "cf/config";

// Only files, no code: `cf deploy site` uploads the directory as it is.
export default defineConfig({
	worker: {
		name: "mermaid-sans",
		compatibilityDate: "2026-12-08",
	},
});
