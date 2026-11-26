from autochannel.agent.signing import sign, verify

KEY = b"k" * 32
NOW = 1_800_000_000
BODY = b'{"frame_count": 90}'


def _sig(ts: int = NOW, job_id: str = "job-1", body: bytes = BODY) -> str:
    return sign(KEY, ts=ts, job_id=job_id, body=body)


def test_valid_signature_passes() -> None:
    assert verify(KEY, ts=NOW, job_id="job-1", body=BODY, signature=_sig(), now=NOW)


def test_changed_body_fails() -> None:
    assert not verify(
        KEY, ts=NOW, job_id="job-1", body=b'{"frame_count": 91}', signature=_sig(), now=NOW
    )


def test_timestamp_older_than_window_fails() -> None:
    old = NOW - 301
    assert not verify(KEY, ts=old, job_id="job-1", body=BODY, signature=_sig(ts=old), now=NOW)


def test_other_job_id_fails() -> None:
    assert not verify(KEY, ts=NOW, job_id="job-2", body=BODY, signature=_sig(), now=NOW)
