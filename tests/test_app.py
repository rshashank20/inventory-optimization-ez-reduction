import py_compile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_app_compiles():
    py_compile.compile(str(ROOT / "app.py"), doraise=True)


def test_dashboard_and_preview_exist():
    assert (ROOT / "dashboard.html").stat().st_size > 1000
    assert (ROOT / "docs" / "dashboard_preview.png").stat().st_size > 1000
    assert (ROOT / "Inventory_Optimization_EZ_Reduction.xlsx").exists()
    assert (ROOT / "data" / "processed" / "buyer_execution_queue.csv").stat().st_size > 100
