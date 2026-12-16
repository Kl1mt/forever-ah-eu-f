import pytest

from fah.strategy.fees import cut, proceeds


@pytest.mark.parametrize(
    ("total", "faction_cut", "faction_net", "bw_cut", "bw_net"),
    [
        (100_000, 5_000, 95_000, 15_000, 85_000),
        (6_713, 335, 6_378, 1_006, 5_707),
        (1_251, 62, 1_189, 187, 1_064),
        (183, 9, 174, 27, 156),
        (10, 0, 10, 1, 9),
    ],
)
def test_cut_table(
    total: int, faction_cut: int, faction_net: int, bw_cut: int, bw_net: int
) -> None:
    assert cut(total, 500) == faction_cut
    assert proceeds(total, 500) == faction_net
    assert cut(total, 1500) == bw_cut
    assert proceeds(total, 1500) == bw_net
