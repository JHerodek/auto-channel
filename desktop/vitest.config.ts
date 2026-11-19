import { defineConfig } from "vitest/config";

// Cobertura medida no código testável sem Electron real. window.ts e index.ts
// dependem de janela e IPC do Electron: ficam para a fumaça manual (F2-T17).
export default defineConfig({
  test: {
    include: ["src/**/*.test.ts"],
    coverage: {
      provider: "v8",
      include: ["src/main/security.ts"],
      thresholds: { lines: 80, functions: 80, branches: 80, statements: 80 },
    },
  },
});
