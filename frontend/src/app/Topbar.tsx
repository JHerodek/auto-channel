import { PowerMenu } from '@/features/auth/PowerMenu';
import { HELP_OPEN_EVENT } from '@/features/help/HelpPanel';
import { ProjectSwitcher } from '@/features/projects/ProjectSwitcher';
import { t } from '@/lib/i18n';
import { useTheme } from '@/app/theme';
import type { ThemeMode } from '@/app/theme';

const MODES: ThemeMode[] = ['light', 'dark', 'system'];
const MODE_KEY: Record<ThemeMode, string> = {
  light: 'theme.light',
  dark: 'theme.dark',
  system: 'theme.system',
};

export function Topbar() {
  const { mode, setMode } = useTheme();
  return (
    <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-border bg-bg px-4 py-3 md:pl-20 xl:pl-60">
      <div data-tour="project">
        <ProjectSwitcher />
      </div>
      <div className="flex items-center gap-2">
        <div
          role="group"
          aria-label={t('topbar.theme')}
          className="flex rounded-[var(--radius-control)] border border-border bg-surface p-1"
        >
          {MODES.map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={mode === value}
              onClick={() => {
                setMode(value);
              }}
              className={`rounded-[var(--radius-control)] px-2 py-1 text-sm focus-visible:outline focus-visible:outline-2 ${
                mode === value ? 'bg-surface-2 font-semibold text-text' : 'text-muted'
              }`}
            >
              {t(MODE_KEY[value])}
            </button>
          ))}
        </div>
        <button
          type="button"
          aria-label={t('topbar.help')}
          title={t('topbar.helpHint')}
          data-tour="help"
          onClick={() => {
            window.dispatchEvent(new Event(HELP_OPEN_EVENT));
          }}
          className="rounded-[var(--radius-control)] border border-border px-2 py-1 text-text"
        >
          <span aria-hidden="true">?</span>
        </button>
        <PowerMenu />
      </div>
    </header>
  );
}
