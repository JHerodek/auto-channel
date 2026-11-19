import { defineConfig } from "vitest/config";

// Cobertura medida no código testável sem Electron real. window.ts e index.ts
// dependem de janela e IPC do Electron: ficam para a fumaça manual (F2-T17).
// O supervisor é testado com um filho falso real (servidor HTTP em `node -e`).
export default defineConfig({
  test: {
    include: ["src/**/*.test.ts", "build/**/*.test.ts"],
    coverage: {
      provider: "v8",
      include: [
        "src/main/security.ts",
        "src/main/logging.ts",
        "src/main/paths.ts",
        "src/main/screens.ts",
        "src/main/sidecar/*.ts",
        "src/main/desktop-config.ts",
        "src/main/quit.ts",
        "src/main/tray-menu.ts",
        "src/main/autostart.ts",
        "src/main/notifications.ts",
      ],
      exclude: ["**/*.test.ts"],
      thresholds: { lines: 80, functions: 80, branches: 80, statements: 80 },
    },
  },
});
