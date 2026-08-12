#!/usr/bin/env python3
"""Render a WiredTiger verify -d dump_pages output as a PNG.

The input is diagnostic output from a WiredTiger B-tree. WiredTiger's output
format has evolved, so the parser intentionally accepts several spellings of
page metadata and keeps a fallback layout when child-address references are
not present in the dump.
"""
from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import matplotlib.pyplot as plt
import networkx as nx


ADDRESS_RE = re.compile(
    r"\[(?P<file>\d+):\s*(?P<start>\d+)-(?P<stop>\d+),\s*"
    r"(?P<size>\d+),\s*(?P<gen>\d+)\]"
)
PAGE_RE = re.compile(r"^\s*-\s*(?P<header>.*?\b(?P<kind>internal|leaf)\s*)\s*$")
KV_RE = re.compile(
    r"^\s*(?P<key>page_type|entries|dsk_mem_size|memory-size|"
    r"memory_size|write_gen|depth|disk|address|addr)\s*:\s*(?P<value>.*)$",
    re.IGNORECASE,
)


@dataclass
class Page:
    page_id: str
    kind: str
    header: str
    indent: int
    metadata: Dict[str, str] = field(default_factory=dict)
    raw: List[str] = field(default_factory=list)

    @property
    def address_key(self) -> Optional[str]:
        match = ADDRESS_RE.search(self.header)
        if not match:
            return None
        return address_key(match.groupdict())

    @property
    def short_address(self) -> str:
        match = ADDRESS_RE.search(self.header)
        if not match:
            return self.page_id[:18]
        return f"{match.group('start')}-{match.group('stop')}"


def address_key(groups: Dict[str, str]) -> str:
    return ":".join(groups[name] for name in ("file", "start", "stop", "size", "gen"))


def normalize_address(text: str) -> Optional[str]:
    match = ADDRESS_RE.search(text)
    return address_key(match.groupdict()) if match else None


def parse_int(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    match = re.search(r"\d+", value.replace(",", ""))
    return int(match.group()) if match else None


def parse_dump(path: Path) -> Tuple[List[Page], Optional[str]]:
    lines = path.read_text(errors="replace").splitlines()
    pages: List[Page] = []
    checkpoint = None
    current: Optional[Page] = None

    for line in lines:
        if "ckpt_name:" in line:
            checkpoint = line.split("ckpt_name:", 1)[1].strip().split()[0]
        elif "WiredTigerCheckpoint." in line and checkpoint is None:
            checkpoint = re.search(r"WiredTigerCheckpoint\.\S+", line).group(0)

        match = PAGE_RE.match(line)
        if match:
            if current is not None:
                pages.append(current)
            header = match.group("header").strip()
            kind = match.group("kind").lower()
            page_id = normalize_address(header) or f"page-{len(pages)}"
            current = Page(
                page_id=page_id,
                kind=kind,
                header=header,
                indent=len(line) - len(line.lstrip()),
            )
            continue

        if current is None:
            continue
        current.raw.append(line)
        kv = KV_RE.match(line)
        if kv:
            current.metadata[kv.group("key").lower().replace("-", "_")] = kv.group("value").strip()

    if current is not None:
        pages.append(current)
    return pages, checkpoint


def child_edges(pages: List[Page]) -> Tuple[List[Tuple[str, str]], bool]:
    by_address = {page.address_key: page for page in pages if page.address_key}
    edges: List[Tuple[str, str]] = []
    exact = False

    for parent in pages:
        if parent.kind != "internal":
            continue
        parent_addr = parent.address_key or parent.page_id
        text = "\n".join(parent.raw)
        for match in ADDRESS_RE.finditer(text):
            child_addr = address_key(match.groupdict())
            if child_addr == parent.address_key:
                continue
            if child_addr in by_address and (parent_addr, child_addr) not in edges:
                edges.append((parent_addr, child_addr))
                exact = True

    if exact:
        return edges, True

    # Fallback for older/non-diagnostic output where child address cookies are
    # not printed: retain the page inventory and create an educational layout.
    internal = [p for p in pages if p.kind == "internal"]
    leaves = [p for p in pages if p.kind == "leaf"]
    if not pages:
        return [], False
    root = internal[0] if internal else pages[0]
    internal_children = internal[1:]
    for page in internal_children:
        edges.append((root.page_id, page.page_id))
    for page in leaves:
        parent = internal_children[(len(edges) + len(page.raw)) % len(internal_children)] if internal_children else root
        edges.append((parent.page_id, page.page_id))
    return edges, False


def page_level_graph(pages: List[Page], edges: List[Tuple[str, str]]) -> nx.DiGraph:
    graph = nx.DiGraph()
    lookup = {page.address_key or page.page_id: page for page in pages}
    for page in pages:
        node_id = page.address_key or page.page_id
        graph.add_node(node_id, page=page)
    graph.add_edges_from(edges)

    roots = [node for node in graph if graph.in_degree(node) == 0]
    if not roots and pages:
        roots = [pages[0].address_key or pages[0].page_id]
    levels: Dict[str, int] = {}
    for root in roots:
        for node, distance in nx.single_source_shortest_path_length(graph, root).items():
            levels[node] = max(levels.get(node, 0), distance)
    for node in graph:
        page = lookup[node]
        if node not in levels:
            levels[node] = 0 if page.kind == "internal" else 2
        graph.nodes[node]["level"] = levels[node]
    return graph


def label_for(page: Page) -> str:
    entries = parse_int(page.metadata.get("entries"))
    disk_size = parse_int(page.metadata.get("dsk_mem_size"))
    stats = []
    if entries is not None:
        stats.append(f"entries={entries}")
    if disk_size is not None:
        stats.append(f"disk={disk_size} B")
    suffix = "\n" + "\n".join(stats) if stats else ""
    return f"{page.kind.upper()}\n{page.short_address}{suffix}"


def render(pages: List[Page], edges: List[Tuple[str, str]], exact: bool, output: Path, checkpoint: Optional[str]) -> None:
    graph = page_level_graph(pages, edges)
    fig, ax = plt.subplots(figsize=(18, 11), dpi=160)
    if not graph:
        ax.text(0.5, 0.5, "No page records found in dump_pages output", ha="center", va="center")
        ax.axis("off")
        fig.savefig(output, bbox_inches="tight")
        return

    levels = nx.get_node_attributes(graph, "level")
    pos = nx.multipartite_layout(graph, subset_key=lambda n: levels[n], align="vertical", scale=2.0)
    # Give the root/internal layers a little more horizontal breathing room.
    pos = {node: (xy[0] * 1.35, xy[1]) for node, xy in pos.items()}

    internal = [node for node in graph if graph.nodes[node]["page"].kind == "internal"]
    leaves = [node for node in graph if graph.nodes[node]["page"].kind == "leaf"]
    nx.draw_networkx_edges(graph, pos, ax=ax, arrows=True, arrowsize=16, width=1.6, edge_color="#94a3b8")
    nx.draw_networkx_nodes(graph, pos, nodelist=internal, node_color="#2563eb", node_size=3500, node_shape="o", ax=ax)
    nx.draw_networkx_nodes(graph, pos, nodelist=leaves, node_color="#f59e0b", node_size=3500, node_shape="s", ax=ax)
    labels = {node: label_for(graph.nodes[node]["page"]) for node in graph}
    nx.draw_networkx_labels(graph, pos, labels=labels, font_size=7, font_color="white", ax=ax)

    mode = "exact child-address edges" if exact else "fallback educational layout; child addresses were not present"
    ax.set_title(
        "MongoDB WiredTiger index B-tree\n"
        f"pages={len(pages)}  internal={len(internal)}  leaf={len(leaves)}  edges={len(edges)}\n"
        f"{mode}" + (f"  checkpoint={checkpoint}" if checkpoint else ""),
        fontsize=14,
        pad=18,
    )
    ax.text(
        0.01,
        0.01,
        "Blue = internal/root page    Orange = leaf page    "
        "The index stores KeyString keys and RecordId references, not full BSON documents.",
        transform=ax.transAxes,
        fontsize=9,
        color="#334155",
    )
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(output, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render WiredTiger dump_pages output as a B-tree PNG")
    parser.add_argument("dump", type=Path, help="Path to index_dump_pages.txt")
    parser.add_argument("output", type=Path, nargs="?", default=Path("btree.png"))
    args = parser.parse_args()
    pages, checkpoint = parse_dump(args.dump)
    edges, exact = child_edges(pages)
    render(pages, edges, exact, args.output, checkpoint)
    print(f"Wrote {args.output}")
    print(f"Parsed pages: {len(pages)}; edges: {len(edges)}; exact edges: {exact}")
    if not exact:
        print("Note: this PNG is a page-level educational fallback; rerun with a diagnostic wt build that emits child addresses.")


if __name__ == "__main__":
    main()
