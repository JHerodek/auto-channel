"""Re-exporta a validação de argumentos. A regra vive em `argcheck.py` (o backend a usa também)."""

from argcheck import ArgumentRefusedError, fill_placeholders, validate_ffmpeg_args

__all__ = ["ArgumentRefusedError", "fill_placeholders", "validate_ffmpeg_args"]
