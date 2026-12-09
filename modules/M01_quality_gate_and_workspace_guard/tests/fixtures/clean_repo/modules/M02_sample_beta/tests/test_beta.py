from m02_sample_beta.api import build_beta_amount


def test_build_beta() -> None:
    assert build_beta_amount(4) == 4
