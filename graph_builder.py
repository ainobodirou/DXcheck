from urllib.parse import quote

from models import Component, DependencyGraph


class GraphBuilder:
    def _extract_nodes(
        self, sbom: dict
    ) -> tuple[dict[str, Component], dict[str, str], set[str]]:
        nodes: dict[str, Component] = {}
        aliases: dict[str, str] = {}
        excluded_refs: set[str] = set()
        package_refs: dict[tuple[str, str], str] = {}

        root = sbom.get("metadata", {}).get("component", {})
        root_ref = root.get("bom-ref")
        if root_ref is not None:
            name = root["name"]
            nodes[root_ref] = Component(
                bom_ref=root_ref,
                purl=root.get("purl") or f"pkg:generic/{quote(name, safe='')}",
                name=name,
                version=root.get("version", ""),
            )

        for entry in sbom.get("components", []):
            ref = entry["bom-ref"]
            if ref == root_ref:
                continue
            if self._is_inventory_component(entry):
                excluded_refs.add(ref)
                continue

            component = Component(
                bom_ref=ref,
                purl=entry["purl"],
                name=entry["name"],
                version=entry["version"],
            )
            identity = (component.purl, component.version)
            canonical_ref = package_refs.setdefault(identity, ref)
            if canonical_ref == ref:
                nodes[ref] = component
            else:
                aliases[ref] = canonical_ref

        return nodes, aliases, excluded_refs

    @staticmethod
    def _is_inventory_component(entry: dict) -> bool:
        return entry.get("type") == "file" or any(
            prop["name"] == "syft:package:type"
            and prop.get("value") == "github-action-workflow"
            for prop in entry.get("properties", [])
        )

    def _extract_edges(
        self, sbom: dict, aliases: dict[str, str], excluded_refs: set[str]
    ) -> set[tuple[str, str]]:
        edges: set[tuple[str, str]] = set()
        for dependency in sbom.get("dependencies", []):
            source = dependency["ref"]
            if source in excluded_refs:
                continue
            for target in dependency.get("dependsOn", []):
                if target not in excluded_refs:
                    edges.add((aliases.get(source, source), aliases.get(target, target)))
        return edges

    def build(self, sbom: dict) -> DependencyGraph:
        nodes, aliases, excluded_refs = self._extract_nodes(sbom)
        edges = self._extract_edges(sbom, aliases, excluded_refs)
        self._validate_graph(nodes, edges)
        return DependencyGraph(nodes=nodes, edges=edges)

    def _validate_graph(
        self, nodes: dict[str, Component], edges: set[tuple[str, str]]
    ) -> None:
        for source, target in edges:
            if source not in nodes or target not in nodes:
                raise ValueError(f"Invalid Dependancy edge: {source} -> {target}")
