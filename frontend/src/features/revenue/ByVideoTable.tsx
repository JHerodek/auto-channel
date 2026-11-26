import type { components } from '@/api/schema';
import { type Column, DataTable } from '@/components/DataTable';
import { t } from '@/lib/i18n';

import { NoData } from './NoData';
import { USD_VIEW, type MoneyView } from './money';

type VideoRow = components['schemas']['RevenueVideoRowOut'];

const INTEGER = new Intl.NumberFormat('pt-BR');

function columnsFor(money: MoneyView): Column<VideoRow>[] {
  return [
    { key: 'label', header: t('revenue.video.video'), render: (row) => row.label },
    {
      key: 'revenue',
      header: t('revenue.video.revenue'),
      render: (row) => money.format(row.revenue_usd),
    },
    {
      key: 'views',
      header: t('revenue.video.views'),
      render: (row) => INTEGER.format(row.views),
    },
    {
      key: 'rpm',
      header: t('revenue.video.rpm'),
      render: (row) =>
        row.rpm === null ? <NoData hint={t('revenue.video.rpmNoData')} /> : money.format(row.rpm),
    },
  ];
}

/** Receita por vídeo; a linha "Canal (sem vídeo)" é a receita que o YouTube não associa a um vídeo. */
export function ByVideoTable({
  rows,
  money = USD_VIEW,
}: {
  rows: VideoRow[];
  /** Moeda de exibição; os valores chegam em USD. Padrão: USD. */
  money?: MoneyView;
}) {
  return (
    <DataTable
      label={t('revenue.video.label')}
      columns={columnsFor(money)}
      rows={rows}
      rowKey={(row) => row.publication_id ?? 'channel'}
      emptyState={<p className="text-sm text-muted">{t('revenue.video.empty')}</p>}
    />
  );
}
