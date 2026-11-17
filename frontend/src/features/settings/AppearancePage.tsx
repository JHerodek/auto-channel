import { useTheme } from '@/app/theme';
import type { ThemeMode } from '@/app/theme';
import { t } from '@/lib/i18n';

const MODES: { value: ThemeMode; key: string }[] = [
  { value: 'light', key: 'theme.light' },
  { value: 'dark', key: 'theme.dark' },
  { value: 'system', key: 'theme.system' },
];

/** Aparência: o mesmo seletor de tema da barra superior, com texto explicativo. */
export default function AppearancePage() {
  const { mode, setMode } = useTheme();
  return (
    <section className="max-w-xl space-y-3">
      <h2 className="text-lg font-semibold">{t('settings.appearance.title')}</h2>
      <fieldset className="space-y-2">
        <legend className="text-sm text-muted">{t('settings.appearance.help')}</legend>
        {MODES.map((item) => (
          <label key={item.value} className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="theme"
              value={item.value}
              checked={mode === item.value}
              onChange={() => {
                setMode(item.value);
              }}
            />
            {t(item.key)}
          </label>
        ))}
      </fieldset>
    </section>
  );
}
