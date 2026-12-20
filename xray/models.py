from dataclasses import dataclass


@dataclass(frozen=True)
class CacheConfig:
    l1_size: int = 32768
    l2_size: int = 262144
    line_size: int = 64
    associativity: int = 8


@dataclass(frozen=True)
class ToolStatus:
    gcc: bool
    valgrind: bool
    strace: bool
    perf: bool
    addr2line: bool
