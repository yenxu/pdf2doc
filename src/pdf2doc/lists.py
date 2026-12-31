"""Flat list items to a nested tree, as HTML needs it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from pdf2doc.model import Block, ListItem


@dataclass
class ListNode:
    index: int
    item: ListItem
    children: list[ListNode] = field(default_factory=list)


@dataclass
class ListGroup:
    items: list[ListNode]


def group_lists(blocks: Sequence[Block]) -> list[tuple[int, Block] | ListGroup]:
    """Bundle neighbouring list items; the index is each block's position in the document."""
    out: list[tuple[int, Block] | ListGroup] = []
    stack: list[ListNode] = []
    for index, block in enumerate(blocks):
        if not isinstance(block, ListItem):
            stack = []
            out.append((index, block))
            continue
        node = ListNode(index, block)
        while stack and stack[-1].item.depth >= block.depth:
            stack.pop()
        if stack:
            stack[-1].children.append(node)
        elif out and isinstance(out[-1], ListGroup):
            out[-1].items.append(node)
        else:
            out.append(ListGroup([node]))
        stack.append(node)
    return out
