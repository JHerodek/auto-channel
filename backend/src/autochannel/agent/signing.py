"""Assinatura HMAC de `complete`/`fail` do agente (F6-T01b, passo 1). Função pura, sem I/O."""

import hashlib
import hmac
from typing import Final

WINDOW_S: Final = 300  # janela anti-replay (ficha F6-T01b)
TIMESTAMP_HEADER: Final = "X-AC-Timestamp"
SIGNATURE_HEADER: Final = "X-AC-Signature"


def sign(key: bytes, *, ts: int, job_id: str, body: bytes) -> str:
    msg = f"{ts}.{job_id}.".encode() + hashlib.sha256(body).hexdigest().encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def verify(
    key: bytes,
    *,
    ts: int,
    job_id: str,
    body: bytes,
    signature: str,
    now: int,
    window_s: int = WINDOW_S,
) -> bool:
    if abs(now - ts) > window_s:
        return False
    expected = sign(key, ts=ts, job_id=job_id, body=body)
    return hmac.compare_digest(expected, signature)
