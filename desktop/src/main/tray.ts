import { Menu, nativeImage, Tray } from "electron";
import { buildTrayMenu, type TrayHandlers } from "./tray-menu";

/** Cria o ícone da bandeja. O clique simples alterna mostrar e ocultar a janela. */
export function createTray(
  iconPath: string,
  handlers: TrayHandlers & { toggleWindow: () => void },
): Tray {
  const tray = new Tray(nativeImage.createFromPath(iconPath));
  tray.setToolTip("Auto-Channel");
  const items = buildTrayMenu(handlers).map((item) =>
    "type" in item
      ? item
      : {
          label: item.label,
          click: () => {
            item.click();
          },
        },
  );
  tray.setContextMenu(Menu.buildFromTemplate(items));
  tray.on("click", () => {
    handlers.toggleWindow();
  });
  return tray;
}
