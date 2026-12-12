Use pytest 9.2 with pytest-asyncio 1.5 (auto mode, one shared session loop, async fixtures supported). Import pytest. Test functions named test_*; use ordinary pytest assert statements and with pytest.raises(ValueError) as caught: ... then caught.value. Name-injected dependencies: annotate the injected resource's type, not the fixture type. Use @pytest.fixture or @pytest.fixture(scope="session") on generator fixtures; arguments name other fixtures. Async generator fixtures yield resources in exactly the same way. Use try/finally around yield for cleanup. Import Generator and AsyncGenerator from collections.abc.

@pytest.mark.parametrize(("item", "count"), [
    pytest.param("hi", 2, id="short"),
    pytest.param("bye", 3, id="long"),
])
def test_length(item: str, count: int) -> None:
    assert len(item) == count

Stack @pytest.mark.parametrize("flag", [True, False], ids=["on","off"]) for a Cartesian product. Dynamically assembled lists of pytest.param are fine. IDs must be unique; use explicit stable names.
