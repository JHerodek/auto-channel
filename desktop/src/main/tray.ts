import { Menu, nativeImage, Tray } from "electron";
import { buildTrayMenu, type TrayHandlers } from "./tray-menu";

function applyMenu(tray: Tray, handlers: TrayHandlers, agentLabel?: string): void {
  const items = buildTrayMenu(handlers, agentLabel).map((item) =>
    "type" in item
      ? item
      : {
          label: item.label,
          enabled: item.enabled ?? true,
          click: () => {
            item.click();
          },
        },
  );
  tray.setContextMenu(Menu.buildFromTemplate(items));
}

/** Troca só o texto do estado do agente no menu (F6-T05). */
export function setTrayAgentLabel(tray: Tray, handlers: TrayHandlers, agentLabel: string): void {
  applyMenu(tray, handlers, agentLabel);
}

/** Cria o ícone da bandeja. O clique simples alterna mostrar e ocultar a janela. */
export function createTray(
  iconPath: string,
  handlers: TrayHandlers & { toggleWindow: () => void },
  agentLabel?: string,
): Tray {
  const tray = new Tray(nativeImage.createFromPath(iconPath));
  tray.setToolTip("Auto-Channel");
  applyMenu(tray, handlers, agentLabel);
  tray.on("click", () => {
    handlers.toggleWindow();
  });
  return tray;
}
