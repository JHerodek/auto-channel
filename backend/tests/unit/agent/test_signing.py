from autochannel.agent.signing import sign, verify

KEY = b"k" * 32
BODY = b'{"frame_count": 90}'
JOB = "job-1"
NOW = 1_800_000_000


def _sig(ts: int = NOW, body: bytes = BODY, job: str = JOB) -> str:
    return sign(KEY, ts=ts, job_id=job, body=body)


def test_valid_signature_passes() -> None:
    assert verify(KEY, ts=NOW, job_id=JOB, body=BODY, signature=_sig(), now=NOW)


def test_changed_body_fails() -> None:
    assert not verify(
        KEY, ts=NOW, job_id=JOB, body=b'{"frame_count": 91}', signature=_sig(), now=NOW
    )


def test_timestamp_301_seconds_old_fails() -> None:
    old = NOW - 301
    assert not verify(KEY, ts=old, job_id=JOB, body=BODY, signature=_sig(old), now=NOW)


def test_different_job_id_fails() -> None:
    assert not verify(KEY, ts=NOW, job_id="job-2", body=BODY, signature=_sig(), now=NOW)
