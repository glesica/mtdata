from unittest.mock import patch

from mtdata.__main__ import _main
from mtdata.manifest import ALL_DATASETS, ALL_STORES


def test_dry_run_defaults(capsys):
    with patch("mtdata.__main__.Registry") as registry:
        _main(["--dry-run"])
        registry.assert_not_called()

    stores = ", ".join(store.name() for store in ALL_STORES)
    assert capsys.readouterr().out.splitlines() == [
        "Dry run (namespace: data)",
        *(f"{dataset.name()} -> {stores}" for dataset in ALL_DATASETS),
    ]


def test_dry_run_uses_resolved_selections(capsys):
    with patch("mtdata.__main__.Registry") as registry:
        _main(["--dry-run", "-d", "air_quality, unknown", "-s", "csv", "-n", "reports"])
        registry.assert_not_called()

    output = capsys.readouterr().out.splitlines()
    assert output[0].startswith("invalid dataset (unknown)")
    assert output[1:] == ["Dry run (namespace: reports)", "air_quality -> csv"]


def test_dry_run_does_not_fall_back_to_all_stores(capsys):
    with patch("mtdata.__main__.Registry") as registry:
        _main(["--dry-run", "-d", "air_quality", "-s", "unknown"])
        registry.assert_not_called()

    assert "air_quality -> (no stores)" in capsys.readouterr().out


def test_normal_run_still_updates():
    with patch("mtdata.__main__.Registry") as registry:
        _main(["-n", "reports"])
        registry.return_value.update.assert_called_once_with("reports")
