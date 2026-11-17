import { EmptyState } from '@/components/EmptyState';
import { t } from '@/lib/i18n';

export function PlaceholderPage() {
  return <EmptyState title={t('placeholder.title')} description={t('placeholder.description')} />;
}
