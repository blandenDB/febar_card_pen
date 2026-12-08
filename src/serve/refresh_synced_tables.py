"""Refresh the Lakebase synced tables (SNAPSHOT mode) by starting each table's
pipeline and waiting for it. Prints a JSON summary as the last line.

--drop-views first drops Postgres views that select * from a synced table (recreated by the
postgres_setup task that runs next), so a column change in a source table can sync (run 7)."""
import argparse, json, time
from databricks.sdk import WorkspaceClient

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tables", required=True, help="comma-separated UC names of synced tables")
    ap.add_argument("--drop-views", default="", help="comma-separated Postgres views to drop before syncing")
    ap.add_argument("--endpoint", default="projects/cards-lakebase/branches/production/endpoints/primary")
    ap.add_argument("--database", default="cards")
    a = ap.parse_args()
    w = WorkspaceClient()
    dropped = []
    if a.drop_views:
        import psycopg
        from psycopg import sql
        ep = w.postgres.get_endpoint(name=a.endpoint)
        cred = w.postgres.generate_database_credential(endpoint=a.endpoint)
        with psycopg.connect(host=ep.status.hosts.host, dbname=a.database, user=w.current_user.me().user_name,
                             password=cred.token, sslmode="require", autocommit=True) as conn, conn.cursor() as cur:
            for v in a.drop_views.split(","):
                schema, name = v.split(".")
                cur.execute(sql.SQL("DROP VIEW IF EXISTS {}.{}").format(sql.Identifier(schema), sql.Identifier(name)))
                dropped.append(v)
    started = {}
    for t in a.tables.split(","):
        st = w.postgres.get_synced_table(name=f"synced_tables/{t}")
        pid = st.status.pipeline_id
        started[t] = (pid, w.pipelines.start_update(pipeline_id=pid).update_id)
    result = {}
    for t, (pid, uid) in started.items():
        while True:
            u = w.pipelines.get_update(pipeline_id=pid, update_id=uid).update
            if u.state.value in ("COMPLETED", "FAILED", "CANCELED"):
                break
            time.sleep(15)
        state = w.postgres.get_synced_table(name=f"synced_tables/{t}").status.detailed_state
        result[t.split(".")[-1]] = {"update": u.state.value, "synced_table_state": str(getattr(state, "value", state))}
    ok = all(r["update"] == "COMPLETED" for r in result.values())
    print(json.dumps({"step": "refresh_synced_tables", "status": "ok" if ok else "failed", "views_dropped": dropped, "tables": result}))
    if not ok:
        raise SystemExit("synced table refresh failed")

if __name__ == "__main__":
    main()
