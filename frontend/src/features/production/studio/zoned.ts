// Converte um horário de parede (AAAA-MM-DDTHH:mm) no fuso dado para o instante UTC.
// Usa só o Intl do navegador, então respeita o horário de verão do fuso do projeto.

function offsetMs(instant: Date, timeZone: string): number {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone,
    hourCycle: 'h23',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).formatToParts(instant);
  const field = (type: string) => Number(parts.find((part) => part.type === type)?.value);
  const wallAsUtc = Date.UTC(
    field('year'),
    field('month') - 1,
    field('day'),
    field('hour'),
    field('minute'),
    field('second'),
  );
  return wallAsUtc - Math.floor(instant.getTime() / 1000) * 1000;
}

export function zonedToUtc(local: string, timeZone: string): Date {
  const [datePart = '', timePart = ''] = local.split('T');
  const [year = 0, month = 1, day = 1] = datePart.split('-').map(Number);
  const [hour = 0, minute = 0] = timePart.split(':').map(Number);
  const wallAsUtc = Date.UTC(year, month - 1, day, hour, minute);
  const first = offsetMs(new Date(wallAsUtc), timeZone);
  const guess = wallAsUtc - first;
  const second = offsetMs(new Date(guess), timeZone);
  return new Date(second === first ? guess : wallAsUtc - second);
}
