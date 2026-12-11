"""Register the team's versioned F-17 places without changing earlier maps."""

from hashlib import sha256
from json import dumps

from amode_map.export import to_dict

from amo_main_control.adapters.db.connection import SchemaNotReady
from amo_main_control.adapters.db.rows import Connection


def ensure_places(conn: Connection) -> None:
    """Use the bundled map in the writer transaction. Fail on changed coordinates."""
    data = to_dict()
    digest = sha256(dumps(data, sort_keys=True).encode()).hexdigest()
    version, frame = data['version'], data['map_id']
    with conn.transaction():
        row = conn.execute(
            'SELECT id, frame_id FROM map_versions WHERE version_key = %s', (version,)
        ).fetchone()
        if row is None:
            row = conn.execute(
                """INSERT INTO map_versions VALUES
                (nextval('amo_record_id'), %s, %s, %s, %s, now())
                RETURNING id, frame_id""",
                (version, frame, 'amode_map.export.to_dict', digest),
            ).fetchone()
        map_id, stored_frame = row
        if stored_frame != frame:
            raise SchemaNotReady('Stored map frame differs from the shared map')
        existing = {
            key: (x, y)
            for key, x, y in conn.execute(
                'SELECT place_key, x_m, y_m FROM places WHERE map_version_id = %s',
                (map_id,),
            )
        }
        for place in data['places']:
            key = place['id']
            point = tuple(place['point'])
            if key in existing:
                if existing[key] != point:
                    raise SchemaNotReady(f'Stored coordinates differ for {key}')
                continue
            conn.execute(
                """INSERT INTO places(id, map_version_id, place_key, name, kind, x_m, y_m)
                VALUES (nextval('amo_record_id'), %s, %s, %s, %s, %s, %s)""",
                (map_id, key, key, place['kind'].upper(), *point),
            )
