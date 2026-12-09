from m01_sample_alpha.api import build_alpha


def test_build_alpha() -> None:
    assert build_alpha(3).amount == 3
