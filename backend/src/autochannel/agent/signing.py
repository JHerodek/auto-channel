"""Assinatura HMAC de `complete`/`fail` do agente (F6-T01b). Funções puras, sem I/O.

A assinatura cobre o timestamp, o `job_id` e o hash do corpo: trocar qualquer um invalida.
"""

import hashlib
import hmac
from typing import Final

SIGNATURE_WINDOW_S: Final = 300
TIMESTAMP_HEADER: Final = "X-AC-Timestamp"
SIGNATURE_HEADER: Final = "X-AC-Signature"


def sign(key: bytes, *, ts: int, job_id: str, body: bytes) -> str:
    message = f"{ts}.{job_id}.".encode() + hashlib.sha256(body).hexdigest().encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def verify(
    key: bytes,
    *,
    ts: int,
    job_id: str,
    body: bytes,
    signature: str,
    now: int,
    window_s: int = SIGNATURE_WINDOW_S,
) -> bool:
    if abs(now - ts) > window_s:
        return False
    expected = sign(key, ts=ts, job_id=job_id, body=body)
    return hmac.compare_digest(expected.encode(), signature.encode())
