import re

from perf_common import bench_engine
from sqlalchemy import Connection, text

QUERIES: list[tuple[str, str]] = [
    (
        "Q1a last_checked_at: GROUP BY over all checks (old)",
        "SELECT service_id, max(checked_at) FROM checks GROUP BY service_id",
    ),
    (
        "Q1b last_checked_at: per-service index probe (new)",
        "SELECT s.id, (SELECT max(c.checked_at) FROM checks c WHERE c.service_id = s.id) "
        "FROM services s WHERE s.is_active",
    ),
    (
        "Q2 recent checks of one service (record_check hot path)",
        "SELECT * FROM checks WHERE service_id = {sid} ORDER BY checked_at DESC LIMIT 3",
    ),
    (
        "Q3 open incident of one service",
        "SELECT * FROM incidents WHERE service_id = {sid} AND closed_at IS NULL",
    ),
    (
        "Q4 incident list, first page",
        "SELECT * FROM incidents ORDER BY opened_at DESC, id DESC LIMIT 51",
    ),
    (
        "Q5 incident list of one service",
        "SELECT * FROM incidents WHERE service_id = {sid} "
        "ORDER BY opened_at DESC, id DESC LIMIT 51",
    ),
    (
        "Q6 report aggregate, last 15 minutes",
        "SELECT service_id, count(*), count(*) FILTER (WHERE status = 'down'), "
        "avg(latency_ms), percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) "
        "FROM checks WHERE checked_at >= now() - interval '15 minutes' GROUP BY service_id",
    ),
]


def explain(conn: Connection, sql: str) -> list[str]:
    result = conn.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + sql))
    return [row[0] for row in result]


def execution_ms(plan: list[str]) -> float:
    for line in plan:
        match = re.search(r"Execution Time: ([\d.]+) ms", line)
        if match:
            return float(match.group(1))
    return float("nan")


def main() -> None:
    engine = bench_engine()
    summary: list[tuple[str, float]] = []
    with engine.connect() as conn:
        print(conn.execute(text("SELECT version()")).scalar_one())
        for table in ("services", "checks", "incidents"):
            print(table, conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())
        ids = conn.execute(text("SELECT id FROM services ORDER BY id")).scalars().all()
        sid = ids[len(ids) // 2]
        print(f"sample service id: {sid}\n")

        for label, template in QUERIES:
            query = template.format(sid=sid)
            explain(conn, query)  # warm-up, the second run is reported
            plan = explain(conn, query)
            print(f"### {label}\n{query}\n" + "\n".join(plan) + "\n")
            summary.append((label, execution_ms(plan)))

    print("### Summary: execution time, ms")
    for label, ms in summary:
        print(f"{ms:>10.3f}  {label}")


if __name__ == "__main__":
    main()
