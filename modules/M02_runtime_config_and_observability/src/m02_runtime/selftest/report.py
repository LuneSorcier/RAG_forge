import subprocess
from collections.abc import Callable

from pydantic import BaseModel, Field

from m02_runtime.contracts import ConfigInvalid


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str = Field(description="Check text without the [PASS] prefix, in golden order")
    passed: bool = Field(description="True when the observed behaviour matched the expectation")
    expected: str | None = Field(default=None, description="What a passing run shows")
    actual: str | None = Field(default=None, description="What this run showed")


def guarded_check(sentence: str, probe: Callable[[], SelfTestCheck]) -> SelfTestCheck:
    try:
        return probe()
    except (OSError, ValueError, RuntimeError, ConfigInvalid, subprocess.SubprocessError) as error:
        return SelfTestCheck(
            sentence=sentence,
            passed=False,
            expected="the check runs to the end",
            actual=f"{type(error).__name__}: {error}",
        )
