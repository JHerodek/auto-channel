import { useTheme } from '@/app/theme';
import type { ThemeMode } from '@/app/theme';
import { t } from '@/lib/i18n';

const MODES: ThemeMode[] = ['light', 'dark', 'system'];
const LABEL: Record<ThemeMode, string> = {
  light: 'theme.light',
  dark: 'theme.dark',
  system: 'theme.system',
};

export function AppearancePage() {
  const { mode, setMode } = useTheme();
  return (
    <section className="max-w-xl space-y-3">
      <h2 className="text-lg font-semibold">{t('settings.appearance.title')}</h2>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">{t('topbar.theme')}</legend>
        {MODES.map((value) => (
          <label key={value} className="flex items-center gap-2">
            <input
              type="radio"
              name="theme"
              value={value}
              checked={mode === value}
              onChange={() => {
                setMode(value);
              }}
            />
            {t(LABEL[value])}
          </label>
        ))}
      </fieldset>
    </section>
  );
}
