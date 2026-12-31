import json
import os
import sys
from pathlib import Path

from sqlalchemy.engine import URL
from superset import db, security_manager
from superset.app import create_app


def main() -> None:
    namespace, output = sys.argv[1:]
    app = create_app()
    with app.app_context():
        from superset.connectors.sqla.models import SqlaTable
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice

        admin = security_manager.add_user(
            "dpb",
            "Benchmark",
            "Operator",
            "benchmark@example.invalid",
            security_manager.find_role("Admin"),
            password=os.environ["DPB_SUPERSET_PASSWORD"],
        )
        db.session.commit()
        source = Database(database_name="DPB e-commerce")
        source.set_sqlalchemy_uri(
            URL.create(
                "postgresql+psycopg2",
                "dpb",
                os.getenv("DPB_POSTGRES_PASSWORD", "dpb_local_postgres"),
                "127.0.0.1",
                int(os.getenv("DPB_POSTGRES_PORT", "15432")),
                "dpb",
            ).render_as_string(hide_password=False)
        )
        db.session.add(source)
        db.session.flush()
        charts = []
        mapping = {}
        for view, title in [
            ("by_month", "Revenue by month"),
            ("by_channel", "Revenue by channel"),
            ("by_category", "Revenue by product category"),
        ]:
            dataset = SqlaTable(table_name=view, schema=namespace, database=source)
            db.session.add(dataset)
            dataset.fetch_metadata()
            db.session.flush()
            chart = Slice(
                slice_name=title,
                viz_type="table",
                datasource_id=dataset.id,
                datasource_type="table",
                datasource_name=view,
                owners=[admin],
                cache_timeout=300,
            )
            db.session.add(chart)
            db.session.flush()
            chart.params = json.dumps(
                {
                    "datasource": f"{dataset.id}__table",
                    "viz_type": "table",
                    "slice_id": chart.id,
                    "query_mode": "raw",
                    "all_columns": ["label", "items", "revenue_cents"],
                    "row_limit": 100,
                    "time_range": "No filter",
                    "adhoc_filters": [],
                    "order_by_cols": ['["label", true]'],
                    "server_pagination": False,
                    "show_cell_bars": False,
                }
            )
            charts.append(chart)
            mapping[dataset.id] = view
        root, grid, row, header = "ROOT_ID", "GRID_ID", "ROW-DPB", "HEADER_ID"
        chart_ids = [f"CHART-{chart.id}" for chart in charts]
        position = {
            "DASHBOARD_VERSION_KEY": "v2",
            root: {"id": root, "type": "ROOT", "children": [grid]},
            grid: {"id": grid, "type": "GRID", "children": [row], "parents": [root]},
            row: {
                "id": row,
                "type": "ROW",
                "children": chart_ids,
                "parents": [root, grid],
                "meta": {"background": "BACKGROUND_TRANSPARENT"},
            },
            header: {
                "id": header,
                "type": "HEADER",
                "meta": {"text": "DPB e-commerce performance"},
            },
        }
        for chart, node in zip(charts, chart_ids, strict=True):
            position[node] = {
                "id": node,
                "type": "CHART",
                "children": [],
                "parents": [root, grid, row],
                "meta": {
                    "chartId": chart.id,
                    "sliceName": chart.slice_name,
                    "uuid": str(chart.uuid),
                    "width": 4,
                    "height": 50,
                },
            }
        dashboard = Dashboard(
            dashboard_title="DPB e-commerce performance",
            slug="dpb-ecommerce-performance",
            position_json=json.dumps(position),
            json_metadata=json.dumps(
                {"timed_refresh_immune_slices": [], "stagger_refresh": False}
            ),
            published=True,
            slices=charts,
            owners=[admin],
        )
        db.session.add(dashboard)
        db.session.commit()
        Path(output).write_text(
            json.dumps({"dashboard_id": dashboard.id, "datasets": mapping})
        )


if __name__ == "__main__":
    main()
