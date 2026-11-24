"""Partição do arquivo em partes para o upload `FILE_UPLOAD` do TikTok (F5-T04, função pura).

Regras do Media Transfer Guide (conferidas em 24/11/2026): cada parte tem de 5 MB a 64 MB; a
**última** pode ser maior que `chunk_size`, até 128 MB, e absorve o resto da divisão;
`total_chunk_count = floor(video_size / chunk_size)`, de 1 a 1000. Arquivo menor que 5 MB vai
inteiro numa parte só.
"""

MIN_CHUNK_BYTES = 5 * 1024 * 1024
MAX_CHUNK_BYTES = 64 * 1024 * 1024
MAX_LAST_CHUNK_BYTES = 128 * 1024 * 1024
MAX_CHUNKS = 1000


def plan_chunks(video_size: int, chunk_size: int) -> list[tuple[int, int]]:
    """Devolve [(inicio, fim_inclusivo), ...]. A ÚLTIMA parte absorve o resto da divisão."""
    if video_size <= 0:
        raise ValueError("o arquivo está vazio")
    if video_size < MIN_CHUNK_BYTES:
        # Arquivo pequeno: vai inteiro, a parte pode ser menor que o mínimo.
        return [(0, video_size - 1)]
    if not MIN_CHUNK_BYTES <= chunk_size <= MAX_CHUNK_BYTES:
        raise ValueError("a parte deve ter de 5 MB a 64 MB")
    count = max(1, video_size // chunk_size)
    if count > MAX_CHUNKS:
        raise ValueError("arquivo em partes demais: aumente o tamanho da parte")
    last_size = video_size - (count - 1) * chunk_size
    if last_size > MAX_LAST_CHUNK_BYTES:
        raise ValueError("a última parte passa de 128 MB")
    ranges: list[tuple[int, int]] = []
    start = 0
    for index in range(count):
        end = video_size - 1 if index == count - 1 else start + chunk_size - 1
        ranges.append((start, end))
        start = end + 1
    return ranges
