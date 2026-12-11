from app import smoke


def test_smoke_runs_without_ui_or_network():
    assert smoke.main() == 0
