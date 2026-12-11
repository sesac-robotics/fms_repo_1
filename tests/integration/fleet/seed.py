"""Install synthetic accounts and the current F-17 places into a fresh test database."""

import psycopg
from amo_main_control.application.auth import hash_password
from amo_main_control.application.context import FmsSettings
from amode_map.graph import RoadGraph

SETTINGS = FmsSettings(bays=frozenset({('CHARGE-TEST', 'CHARGE')}))


def seed(dsn: str, graph: RoadGraph) -> None:
    """Create only local, throw-away identities and a test bay at the depot."""
    password = hash_password('integration test only')
    with psycopg.connect(dsn) as conn:
        conn.execute(
            """INSERT INTO amo_accounts(email,name,password_hash,role,status,profile_user_id)
            VALUES ('passenger1@example.test','Rider',%s,'PASSENGER','ACTIVE',1),
                   ('staff@example.test','Staff',%s,'OPERATOR','ACTIVE',NULL)""",
            (password, password),
        )
        conn.execute(
            "INSERT INTO map_versions VALUES (2,%s,%s,'test','test',now())",
            (graph.version, graph.map_id),
        )
        for i, place in enumerate(
            ['S1', 'S2', 'S3', 'S4', 'DEPOT', 'CHARGE-TEST'], 101
        ):
            x, y = graph.places['DEPOT' if place == 'CHARGE-TEST' else place][0]
            conn.execute(
                """INSERT INTO places(id,map_version_id,place_key,name,kind,x_m,y_m)
                VALUES (%s,2,%s,%s,%s,%s,%s)""",
                (i, place, place, 'STOP' if place.startswith('S') else 'DEPOT', x, y),
            )
