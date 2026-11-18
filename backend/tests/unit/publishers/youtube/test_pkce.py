from autochannel.publishers.youtube.auth import challenge_of, new_pkce

# Vetor de teste da RFC 7636, apêndice B.
RFC_VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
RFC_CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_rfc7636_example_vector() -> None:
    assert challenge_of(RFC_VERIFIER) == RFC_CHALLENGE


def test_new_pair_is_consistent_and_unique() -> None:
    first, second = new_pkce(), new_pkce()
    assert first.challenge == challenge_of(first.verifier)
    assert first.verifier != second.verifier
    assert 43 <= len(first.verifier) <= 128
