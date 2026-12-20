from pydantic import BaseModel, Field


class CacheConfig(BaseModel):
    l1_size: int = Field(default=32768, ge=256, le=1048576, description="L1 cache size in bytes")
    l2_size: int = Field(default=262144, ge=1024, le=8388608, description="L2 cache size in bytes")
    line_size: int = Field(default=64, ge=16, le=256, description="Cache line size in bytes")
    associativity: int = Field(default=8, ge=1, le=32, description="Set associativity (ways)")


class RunRequest(BaseModel):
    code: str
    cache_config: CacheConfig = Field(default_factory=CacheConfig)
    max_events: int = Field(default=1500, ge=50, le=10000)


class ResimulateRequest(BaseModel):
    run_id: str
    cache_config: CacheConfig


class ToolStatus(BaseModel):
    gcc: bool
    valgrind: bool
    strace: bool
    perf: bool
    addr2line: bool


class HealthResponse(BaseModel):
    status: str
    os: str
    tools: ToolStatus
    notes: list[str]
