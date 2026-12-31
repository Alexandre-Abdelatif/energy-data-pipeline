import sys

from energy_pipeline.__main__ import main


def test_an_unreadable_warehouse_gives_a_message(tmp_path, monkeypatch, caplog):
    path = tmp_path / "warehouse.duckdb"
    path.write_text("not a database" * 1000)
    monkeypatch.setenv("ENERGY_WAREHOUSE", str(path))
    monkeypatch.setattr(sys, "argv", ["energy_pipeline", "refresh"])
    assert main() == 1
    assert "IOException" in caplog.text
