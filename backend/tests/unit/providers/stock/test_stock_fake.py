from autochannel.providers.stock.fake import NO_RESULT_QUERY, FakeStockProvider


async def test_fake_returns_three_candidates_and_none_for_the_no_result_query() -> None:
    provider = FakeStockProvider()
    found = await provider.search("calm bedroom", min_width=1280, orientation="landscape")
    assert len(found) == 3
    assert len({c.external_id for c in found}) == 3
    assert await provider.search(NO_RESULT_QUERY, min_width=1280, orientation="landscape") == []
