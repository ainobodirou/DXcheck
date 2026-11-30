
import pytest

from copy import deepcopy
from diff_service import DiffService
from models import (
    Component,
    DependencyGraph,
    ChangeType
)


def make_graph(
    packages: list[tuple[str, str]],
    edges: set[tuple[str, str]] | None = None
) -> DependencyGraph:

    nodes: dict[str, Component] = {}

    for name, version in packages:
        bom_ref = f"{name}=={version}"

        nodes[bom_ref] = Component(
            bom_ref=bom_ref,
            name=name,
            version=version,
            purl=f"pkg:pypi/{name}@{version}"
        )

    return DependencyGraph(
        nodes=nodes,
        edges=set() if edges is None else set(edges)
    )


def test_identical_graphs():
    service = DiffService()

    base = make_graph([("click", "8.1.8")])
    head = make_graph([("click", "8.1.8")])

    diff = service.get_diff(base, head)

    assert diff.node_changes == []
    assert diff.edge_changes == []


def test_added_node():
    service = DiffService()

    base = make_graph([("click", "8.1.8")])

    head = make_graph([
        ("click", "8.1.8"),
        ("package-a", "1.0.0")
    ])

    diff = service.get_diff(base, head)

    assert len(diff.node_changes) == 1

    change = diff.node_changes[0]

    assert change.name == "package-a"
    assert change.purl == "pkg:pypi/package-a@1.0.0"
    assert change.change_type == ChangeType.ADDED
    assert change.previous_version is None
    assert change.new_version == "1.0.0"
    assert diff.edge_changes == []


def test_removed_node():
    service = DiffService()

    base = make_graph([
        ("click", "8.1.8"),
        ("package-a", "1.0.0")
    ])

    head = make_graph([("click", "8.1.8")])

    diff = service.get_diff(base, head)

    assert len(diff.node_changes) == 1

    change = diff.node_changes[0]

    assert change.name == "package-a"
    assert change.change_type == ChangeType.REMOVED
    assert change.previous_version == "1.0.0"
    assert change.new_version is None


@pytest.mark.parametrize(
    "previous_version, new_version",
    [
        ("8.1.7", "8.1.8"),
        ("8.1.8", "8.1.7")
    ]
)
def test_updated_node(previous_version, new_version):
    service = DiffService()

    base = make_graph([("click", previous_version)])
    head = make_graph([("click", new_version)])

    diff = service.get_diff(base, head)

    assert len(diff.node_changes) == 1

    change = diff.node_changes[0]

    assert change.name == "click"
    assert change.change_type == ChangeType.UPDATED
    assert change.previous_version == previous_version
    assert change.new_version == new_version
    assert diff.edge_changes == []


def test_added_edge():
    service = DiffService()

    packages = [
        ("package-a", "1.0.0"),
        ("package-b", "2.0.0")
    ]

    base = make_graph(packages)

    head = make_graph(
        packages,
        {
            ("package-a==1.0.0", "package-b==2.0.0")
        }
    )

    diff = service.get_diff(base, head)

    assert diff.node_changes == []
    assert len(diff.edge_changes) == 1

    change = diff.edge_changes[0]

    assert change.source == "pkg:pypi/package-a"
    assert change.target == "pkg:pypi/package-b"
    assert change.change_type == ChangeType.ADDED


def test_removed_edge():
    service = DiffService()

    packages = [
        ("package-a", "1.0.0"),
        ("package-b", "2.0.0")
    ]

    base = make_graph(
        packages,
        {
            ("package-a==1.0.0", "package-b==2.0.0")
        }
    )

    head = make_graph(packages)

    diff = service.get_diff(base, head)

    assert diff.node_changes == []
    assert len(diff.edge_changes) == 1

    change = diff.edge_changes[0]

    assert change.source == "pkg:pypi/package-a"
    assert change.target == "pkg:pypi/package-b"
    assert change.change_type == ChangeType.REMOVED


def test_version_change_preserves_edges():
    service = DiffService()

    base = make_graph(
        [
            ("package-a", "1.0.0"),
            ("package-b", "2.0.0")
        ],
        {
            ("package-a==1.0.0", "package-b==2.0.0")
        }
    )

    head = make_graph(
        [
            ("package-a", "1.1.0"),
            ("package-b", "2.0.0")
        ],
        {
            ("package-a==1.1.0", "package-b==2.0.0")
        }
    )

    diff = service.get_diff(base, head)

    assert len(diff.node_changes) == 1
    assert diff.node_changes[0].change_type == ChangeType.UPDATED
    assert diff.edge_changes == []


def test_duplicate_normalized_identity():
    service = DiffService()

    base = make_graph([
        ("click", "8.1.7"),
        ("click", "8.1.8")
    ])

    head = make_graph([])

    with pytest.raises(ValueError, match="Duplicate package identity"):
        service.get_diff(base, head)


def test_original_graphs_remain_unchanged():
    service = DiffService()

    base = make_graph(
        [
            ("package-a", "1.0.0"),
            ("package-b", "2.0.0")
        ],
        {
            ("package-a==1.0.0", "package-b==2.0.0")
        }
    )

    head = make_graph([
        ("package-a", "1.1.0")
    ])

    original_base = deepcopy(base)
    original_head = deepcopy(head)

    service.get_diff(base, head)

    assert base == original_base
    assert head == original_head


def test_consecutive_comparisons_are_independent():
    service = DiffService()

    base = make_graph([])
    head = make_graph([("click", "8.1.8")])

    first_diff = service.get_diff(base, head)
    second_diff = service.get_diff(head, head)

    assert len(first_diff.node_changes) == 1
    assert second_diff.node_changes == []
    assert second_diff.edge_changes == []
    assert first_diff.node_changes is not second_diff.node_changes


def test_empty_graphs():
    service = DiffService()

    diff = service.get_diff(
        make_graph([]),
        make_graph([])
    )

    assert diff.node_changes == []
    assert diff.edge_changes == []


def test_combined_graph_changes():
    service = DiffService()

    base = make_graph(
        [
            ("package-a", "1.0.0"),
            ("package-b", "2.0.0")
        ],
        {
            ("package-a==1.0.0", "package-b==2.0.0")
        }
    )

    head = make_graph(
        [
            ("package-a", "1.1.0"),
            ("package-c", "1.0.0")
        ],
        {
            ("package-a==1.1.0", "package-c==1.0.0")
        }
    )

    diff = service.get_diff(base, head)

    assert len(diff.node_changes) == 3
    assert len(diff.edge_changes) == 2

    assert {
        (change.name, change.change_type)
        for change in diff.node_changes
    } == {
        ("package-a", ChangeType.UPDATED),
        ("package-b", ChangeType.REMOVED),
        ("package-c", ChangeType.ADDED)
    }

    assert {
        (change.source, change.target, change.change_type)
        for change in diff.edge_changes
    } == {
        (
            "pkg:pypi/package-a",
            "pkg:pypi/package-b",
            ChangeType.REMOVED
        ),
        (
            "pkg:pypi/package-a",
            "pkg:pypi/package-c",
            ChangeType.ADDED
        )
    }
