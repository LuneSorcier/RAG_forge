from dataclasses import dataclass

from m01_sample_alpha.contracts import AlphaValue


@dataclass(frozen=True)
class BetaValue:
    alpha: AlphaValue
