from pydantic import BaseModel


class ModuleStatus(BaseModel, frozen=True, extra="forbid"):
    ready: bool = True
