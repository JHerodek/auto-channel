import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { IPC } from "../shared/ipc";

// Garante que os canais escritos no preload (sem require local, por causa do sandbox)
// são os mesmos de shared/ipc.ts.
describe("canais IPC do preload", () => {
  it("batem com IPC em shared/ipc.ts", () => {
    const source = readFileSync(path.join(__dirname, "index.ts"), "utf8");
    expect(source).toContain(`const CHANNEL_QUIT = "${IPC.quit}";`);
    expect(source).toContain(`const CHANNEL_VERSION = "${IPC.version}";`);
    expect(source).toContain(`const CHANNEL_RETRY_BACKEND = "${IPC.retryBackend}";`);
    expect(source).toContain(`const CHANNEL_OPEN_LOGS = "${IPC.openLogs}";`);
    expect(source).toContain(`const CHANNEL_SET_AUTOSTART = "${IPC.setAutoStart}";`);
    expect(source).toContain(`const CHANNEL_AGENT_STATUS = "${IPC.agentStatus}";`);
    expect(source).toContain(`const CHANNEL_AGENT_CONFIGURE = "${IPC.agentConfigure}";`);
  });
});
