"""Write a derived Route Server graph without modifying published map files."""

import copy
import json
import math
from pathlib import Path


def validate_source_graph(metadata: dict, source_geojson: str | Path) -> None:
    """Reject a mismatched sidecar/GeoJSON pair before planning or frame conversion."""
    source = json.loads(Path(source_geojson).read_text())
    nodes = {int(n['id']): n for n in metadata['nodes']}
    edges = {int(e['id']): e for e in metadata['edges']}
    seen_nodes, seen_edges = set(), set()
    for feature in source['features']:
        properties = feature['properties']
        feature_id = int(properties['id'])
        if 'startid' not in properties:
            node = nodes.get(feature_id)
            if node is None or feature_id in seen_nodes:
                raise ValueError('Sidecar/GeoJSON node IDs differ')
            if properties['frame'] != metadata['frame']:
                raise ValueError('Sidecar/GeoJSON coordinate frames differ')
            if feature['geometry']['coordinates'] != [node['x'], node['y']]:
                raise ValueError('Sidecar/GeoJSON node coordinates differ')
            seen_nodes.add(feature_id)
        else:
            edge = edges.get(feature_id)
            if edge is None or feature_id in seen_edges:
                raise ValueError('Sidecar/GeoJSON edge IDs differ')
            if (
                properties['startid'] != edge['start']
                or properties['endid'] != edge['end']
            ):
                raise ValueError('Sidecar/GeoJSON directed endpoints differ')
            if (
                properties['cost'] != edge['cost']
                or properties.get('overridable') is not False
            ):
                raise ValueError('Sidecar/GeoJSON edge costs differ')
            if properties['metadata']['kind'] != edge['kind']:
                raise ValueError('Sidecar/GeoJSON movement kind differs')
            seen_edges.add(feature_id)
    if seen_nodes != set(nodes) or seen_edges != set(edges):
        raise ValueError('Incomplete sidecar/GeoJSON pair')


def write_runtime_geojson(
    source_geojson: str | Path,
    destination: str | Path,
    blocked_edges: set[int] | tuple = (),
    frame: str = 'track_map',
) -> None:
    """Preserve source directions/costs and omit only explicitly blocked edges."""
    source, destination = Path(source_geojson), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError('Runtime graph must not overwrite its source')
    if not frame or frame.startswith('/'):
        raise ValueError('A relative, nonempty TF frame name is required')
    graph = copy.deepcopy(json.loads(source.read_text()))
    nodes, edges, node_ids, edge_ids = [], [], set(), set()
    blocked = set(blocked_edges)
    for feature in graph['features']:
        properties = feature['properties']
        feature_id = int(properties['id'])
        if 'startid' not in properties:
            if feature_id in node_ids:
                raise ValueError('Duplicate graph node ID')
            node_ids.add(feature_id)
            if feature['geometry']['type'] != 'Point':
                raise ValueError('Graph nodes must be points')
            xy = feature['geometry']['coordinates']
            if len(xy) != 2 or not all(math.isfinite(x) for x in xy):
                raise ValueError('Invalid node coordinates')
            properties['frame'] = frame
            nodes.append(feature)
        else:
            if feature_id in edge_ids:
                raise ValueError('Duplicate graph edge ID')
            edge_ids.add(feature_id)
            if not math.isfinite(properties['cost']) or properties['cost'] < 0:
                raise ValueError('Invalid graph edge cost')
            if properties.get('overridable') is not False:
                raise ValueError('Published edge costs must remain non-overridable')
            if feature_id not in blocked:
                edges.append(feature)
    for feature in edges:
        properties = feature['properties']
        if properties['startid'] not in node_ids or properties['endid'] not in node_ids:
            raise ValueError('Unknown runtime edge endpoint')
    unknown = blocked - edge_ids
    if unknown:
        raise ValueError(f'Unknown blocked edge IDs: {sorted(unknown)}')
    graph['features'] = nodes + edges
    graph['name'] = f'{graph.get("name", "AMoDE")} / manual initial-pose trial'
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + '.tmp')
    temporary.write_text(json.dumps(graph, separators=(',', ':')) + '\n')
    temporary.replace(destination)
