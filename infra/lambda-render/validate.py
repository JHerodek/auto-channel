"""Re-export fino de `argcheck` (F6-T03a). A imagem copia o `argcheck.py` do pacote ao lado.

Não há regra duplicada aqui: a mesma validação roda no agente e no Lambda.
"""

from argcheck import ArgCheckError, escape_filter_path, fill_placeholders, validate_ffmpeg_args

__all__ = ["ArgCheckError", "escape_filter_path", "fill_placeholders", "validate_ffmpeg_args"]
