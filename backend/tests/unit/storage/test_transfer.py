import uuid

import pytest

from autochannel.domain.errors import DomainError
from autochannel.storage.transfer import transfer_key

P = uuid.UUID("11111111-1111-1111-1111-111111111111")
J = uuid.UUID("22222222-2222-2222-2222-222222222222")


def test_key_has_render_prefix_and_ids() -> None:
    assert transfer_key(P, J, "output.mp4") == f"render/{P}/{J}/output.mp4"


@pytest.mark.parametrize("name", ["../x", "a/b", "..", "Upper.mp4", "", "a b.mp4"])
def test_invalid_names_are_refused(name: str) -> None:
    with pytest.raises(DomainError):
        transfer_key(P, J, name)
