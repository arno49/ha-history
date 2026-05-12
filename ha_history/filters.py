from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatch

from .config import FiltersConfig


@dataclass(frozen=True)
class EntityFilter:
    include_domains: tuple[str, ...]
    exclude_domains: tuple[str, ...]
    exclude_entity_patterns: tuple[str, ...]

    def matches(self, entity_id: str) -> bool:
        domain = entity_domain(entity_id)
        if self.include_domains and domain not in self.include_domains:
            return False
        if domain in self.exclude_domains:
            return False
        return not any(fnmatch(entity_id, pattern) for pattern in self.exclude_entity_patterns)


def entity_domain(entity_id: str) -> str:
    return entity_id.partition(".")[0]


def build_entity_filter(filters: FiltersConfig) -> EntityFilter:
    return EntityFilter(
        include_domains=filters.include_domains,
        exclude_domains=filters.exclude_domains,
        exclude_entity_patterns=filters.exclude_entity_patterns,
    )

