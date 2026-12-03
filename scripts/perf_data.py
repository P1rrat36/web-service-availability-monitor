import argparse
import time

from perf_common import bench_engine
from sqlalchemy import text


def main() -> None:
    parser = argparse.ArgumentParser(description="Fill the benchmark database.")
    parser.add_argument("--services", type=int, default=1000)
    parser.add_argument("--checks", type=int, default=1000, help="checks per service")
    parser.add_argument("--incidents", type=int, default=20, help="closed incidents per service")
    args = parser.parse_args()

    engine = bench_engine()
    started = time.perf_counter()
    with engine.begin() as conn:
        if conn.execute(text("SELECT count(*) FROM services")).scalar_one():
            raise SystemExit("database is not empty")

        owner_id = conn.execute(
            text(
                "INSERT INTO users (email, password_hash, role) "
                "VALUES ('bench@example.com', '!', 'owner') RETURNING id"
            )
        ).scalar_one()

        conn.execute(
            text(
                """
                INSERT INTO services (owner_id, name, url, interval_seconds, timeout_seconds,
                                      expected_status, failure_threshold, is_active)
                SELECT :owner_id, 'svc-' || g, 'https://svc-' || g || '.example.com/health',
                       60, 5.0, 200, 3, true
                FROM generate_series(1, :n) AS g
                """
            ),
            {"owner_id": owner_id, "n": args.services},
        )

        conn.execute(
            text(
                """
                INSERT INTO checks (service_id, checked_at, status, http_status, latency_ms, error)
                SELECT s.id,
                       now() - g * interval '1 minute',
                       CASE WHEN rnd.r < 0.02 THEN 'down' ELSE 'up' END,
                       CASE WHEN rnd.r < 0.02 THEN NULL ELSE 200 END,
                       CASE WHEN rnd.r < 0.02 THEN NULL ELSE 40 + random() * 300 END,
                       CASE WHEN rnd.r < 0.02 THEN 'timeout' ELSE NULL END
                FROM services s
                CROSS JOIN generate_series(0, :m - 1) AS g
                CROSS JOIN LATERAL (SELECT random() AS r) AS rnd
                """
            ),
            {"m": args.checks},
        )

        conn.execute(
            text(
                """
                INSERT INTO incidents (service_id, opened_at, closed_at)
                SELECT s.id, o.t, o.t + interval '10 minutes'
                FROM services s
                CROSS JOIN generate_series(1, :k) AS g
                CROSS JOIN LATERAL (
                    SELECT now() - g * interval '1 hour' - random() * interval '30 minutes' AS t
                ) AS o
                """
            ),
            {"k": args.incidents},
        )
        conn.execute(
            text(
                "INSERT INTO incidents (service_id, opened_at, closed_at) "
                "SELECT id, now() - interval '2 minutes', NULL FROM services WHERE id % 50 = 0"
            )
        )

    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("ANALYZE"))
        for table in ("services", "checks", "incidents"):
            rows, size = conn.execute(
                text(
                    f"SELECT count(*), pg_size_pretty(pg_total_relation_size('{table}')) "
                    f"FROM {table}"
                )
            ).one()
            print(f"{table:<10} rows={rows:<9} size={size}")
    print(f"done in {time.perf_counter() - started:.1f}s")


if __name__ == "__main__":
    main()
