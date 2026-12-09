from m01_sample_alpha.api import build_alpha


def build_beta_amount(amount: int) -> int:
    return build_alpha(amount).amount


def main() -> None:
    return None
