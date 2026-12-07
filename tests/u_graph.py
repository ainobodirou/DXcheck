
import pytest
from diff_service import DiffService
from graph_builder import GraphBuilder
from models import ChangeType, EdgeChanges


def make_component(name: str, version: str) -> dict:
    return {
        "bom-ref": f"{name}=={version}",
        "name": name,
        "version": version,
        "purl": f"pkg:pypi/{name}@{version}"
    }


def test_build_extract_nodes():
    builder = GraphBuilder()

    sbom = {
        "components": [
            make_component("click", "8.1.8")
        ],
        "dependencies": []
    }

    graph = builder.build(sbom)

    assert len(graph.nodes) == 1

    node = graph.nodes["click==8.1.8"]

    assert node.name == "click"
    assert node.version == "8.1.8"
    assert node.purl == "pkg:pypi/click@8.1.8"
    assert node.bom_ref == "click==8.1.8"
    assert graph.edges == set()


def test_get_directed_edges():
    builder = GraphBuilder()

    sbom = {
        "components": [
            make_component("package-a", "1.0.0"),
            make_component("package-b", "2.0.0")
        ],
        "dependencies": [
            {
                "ref": "package-a==1.0.0",
                "dependsOn": ["package-b==2.0.0"]
            }
        ]
    }

    graph = builder.build(sbom)

    assert graph.edges == {
        ("package-a==1.0.0", "package-b==2.0.0")
    }


def test_edges_missing_target():
    builder = GraphBuilder()

    sbom = {
        "components": [
            make_component("package-a", "1.0.0")
        ],
        "dependencies": [
            {
                "ref": "package-a==1.0.0",
                "dependsOn": ["package-b==2.0.0"]
            }
        ]
    }

    with pytest.raises(ValueError):
        builder.build(sbom)


def test_edges_missing_source():
    builder = GraphBuilder()

    sbom = {
        "components": [
            make_component("package-b", "2.0.0")
        ],
        "dependencies": [
            {
                "ref": "package-a==1.0.0",
                "dependsOn": ["package-b==2.0.0"]
            }
        ]
    }

    with pytest.raises(ValueError):
        builder.build(sbom)


def test_multiple_deps():
    builder = GraphBuilder()

    sbom = {
        "components": [
            make_component("package-a", "3.0.0"),
            make_component("package-b", "2.0.0"),
            make_component("package-c", "1.0.0"),
            make_component("package-d", "1.0.0")
        ],
        "dependencies": [
            {
                "ref": "package-b==2.0.0",
                "dependsOn": [
                    "package-d==1.0.0",
                    "package-a==3.0.0"
                ]
            },
            {
                "ref": "package-c==1.0.0",
                "dependsOn": [
                    "package-a==3.0.0",
                    "package-b==2.0.0"
                ]
            }
        ]
    }

    graph = builder.build(sbom)

    assert len(graph.nodes) == 4

    assert graph.edges == {
        ("package-b==2.0.0", "package-d==1.0.0"),
        ("package-b==2.0.0", "package-a==3.0.0"),
        ("package-c==1.0.0", "package-a==3.0.0"),
        ("package-c==1.0.0", "package-b==2.0.0")
    }


def test_missing_depends_on():
    builder = GraphBuilder()

    sbom = {
        "components": [
            make_component("click", "8.1.8")
        ],
        "dependencies": [
            {"ref": "click==8.1.8"}
        ]
    }

    graph = builder.build(sbom)

    assert len(graph.nodes) == 1
    assert graph.edges == set()


def test_missing_dependencies_array():
    builder = GraphBuilder()

    sbom = {
        "components": [
            make_component("click", "8.1.8")
        ]
    }

    graph = builder.build(sbom)

    assert len(graph.nodes) == 1
    assert graph.edges == set()


def test_empty_graph():
    builder = GraphBuilder()

    sbom = {
        "components": [],
        "dependencies": []
    }

    graph = builder.build(sbom)

    assert graph.nodes == {}
    assert graph.edges == set()


@pytest.mark.parametrize(
    "missing_field",
    ["bom-ref", "name", "version", "purl"]
)
def test_missing_required_component_field(missing_field):
    builder = GraphBuilder()

    component = make_component("click", "8.1.8")
    del component[missing_field]

    sbom = {
        "components": [component],
        "dependencies": []
    }

    with pytest.raises(KeyError):
        builder.build(sbom)


def test_duplicate_edges_are_deduplicated():
    builder = GraphBuilder()

    sbom = {
        "components": [
            make_component("package-a", "1.0.0"),
            make_component("package-b", "1.0.0")
        ],
        "dependencies": [
            {
                "ref": "package-a==1.0.0",
                "dependsOn": [
                    "package-b==1.0.0",
                    "package-b==1.0.0"
                ]
            }
        ]
    }

    graph = builder.build(sbom)

    assert graph.edges == {
        ("package-a==1.0.0", "package-b==1.0.0")
    }


@pytest.mark.parametrize("root_in_components", [False, True])
def test_generated_sbom_includes_application_root(root_in_components):
    sbom = {
        "metadata": {
            "component": {
                "bom-ref": "dxcheck-test",
                "name": "dxcheck-test",
                "version": "0.1.0",
            }
        },
        "components": [
            {**make_component("click", "8.1.7"), "bom-ref": "click@8.1.7"},
            {**make_component("colorama", "0.4.6"), "bom-ref": "colorama@0.4.6"},
        ],
        "dependencies": [
            {"ref": "click@8.1.7", "dependsOn": ["colorama@0.4.6"]},
            {"ref": "colorama@0.4.6"},
            {"ref": "dxcheck-test", "dependsOn": ["click@8.1.7"]},
        ],
    }
    if root_in_components:
        sbom["components"].append(sbom["metadata"]["component"])

    graph = GraphBuilder().build(sbom)

    assert set(graph.nodes) == {"dxcheck-test", "click@8.1.7", "colorama@0.4.6"}
    assert graph.nodes["dxcheck-test"].purl == "pkg:generic/dxcheck-test"
    assert graph.edges == {
        ("dxcheck-test", "click@8.1.7"),
        ("click@8.1.7", "colorama@0.4.6"),
    }

    sbom["dependencies"][-1]["dependsOn"].append("colorama@0.4.6")
    head = GraphBuilder().build(sbom)
    diff = DiffService().get_diff(graph, head)

    assert diff.node_changes == []
    assert diff.edge_changes == [
        EdgeChanges("pkg:generic/dxcheck-test", "pkg:pypi/colorama", ChangeType.ADDED)
    ]


def test_syft_inventory_and_duplicate_package_refs():
    click = make_component("click", "8.1.7")
    colorama = make_component("colorama", "0.4.6")
    sbom = {
        "metadata": {"component": {"type": "file", "bom-ref": "source", "name": "dxcheck-test"}},
        "components": [
            click,
            {**click, "bom-ref": "duplicate"},
            make_component("click", "8.1.8"),
            colorama,
            {"type": "file", "bom-ref": "lock", "name": "poetry.lock"},
            {
                "type": "library",
                "bom-ref": "workflow",
                "name": "workflow.yml",
                "properties": [{"name": "syft:package:type", "value": "github-action-workflow"}],
            },
        ],
        "dependencies": [
            {"ref": "source", "dependsOn": ["duplicate", "workflow"]},
            {"ref": "duplicate", "dependsOn": ["colorama==0.4.6", "lock"]},
            {"ref": "lock", "dependsOn": ["click==8.1.7"]},
        ],
    }

    graph = GraphBuilder().build(sbom)

    assert set(graph.nodes) == {"source", "click==8.1.7", "click==8.1.8", "colorama==0.4.6"}
    assert graph.nodes["source"].purl == "pkg:generic/dxcheck-test"
    assert graph.edges == {("source", "click==8.1.7"), ("click==8.1.7", "colorama==0.4.6")}
