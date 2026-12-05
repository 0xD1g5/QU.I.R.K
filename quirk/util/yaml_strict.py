"""Strict YAML loading: refuse duplicate mapping keys (Phase 249 D-10).

``yaml.safe_load`` silently keeps the last of two identical keys, so a second
``connectors:`` or ``security:`` block quietly replaces the first.
``safe_load_strict`` walks the composed node graph and raises
``DuplicateKeyError`` naming the key path and both line numbers. The error
text never carries a value.
"""

from __future__ import annotations

import yaml

_MERGE_TAG = "tag:yaml.org,2002:merge"


class DuplicateKeyError(yaml.YAMLError):
    """A mapping defines the same key twice."""

    def __init__(self, path: str, first_line: int, second_line: int):
        self.path = path
        self.first_line = first_line
        self.second_line = second_line
        self.message = (
            f"duplicate key '{path}' at line {second_line} "
            f"(first defined at line {first_line})"
        )
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


def _check(node, path: str, visited: set) -> None:
    if id(node) in visited:
        return
    visited.add(id(node))
    if isinstance(node, yaml.MappingNode):
        seen: dict = {}
        for key_node, value_node in node.value:
            if not isinstance(key_node, yaml.ScalarNode) or key_node.tag == _MERGE_TAG:
                continue
            ident = (key_node.tag, key_node.value)
            line = key_node.start_mark.line + 1
            child = f"{path}.{key_node.value}" if path else str(key_node.value)
            if ident in seen:
                raise DuplicateKeyError(child, seen[ident], line)
            seen[ident] = line
            _check(value_node, child, visited)
        # Values under non-scalar keys are still walked for nested duplicates.
        for key_node, value_node in node.value:
            if not isinstance(key_node, yaml.ScalarNode):
                _check(value_node, path, visited)
    elif isinstance(node, yaml.SequenceNode):
        for idx, item in enumerate(node.value):
            _check(item, f"{path}[{idx}]", visited)


def safe_load_strict(stream):
    """Like ``yaml.safe_load`` but raises DuplicateKeyError on repeated keys."""
    loader = yaml.SafeLoader(stream)
    try:
        node = loader.get_single_node()
        if node is None:
            return None
        _check(node, "", set())
        return loader.construct_document(node)
    finally:
        loader.dispose()
