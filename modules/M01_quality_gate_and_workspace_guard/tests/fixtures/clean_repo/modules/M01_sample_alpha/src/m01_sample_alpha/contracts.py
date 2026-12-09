from dataclasses import dataclass


@dataclass(frozen=True)
class AlphaValue:
    amount: int
