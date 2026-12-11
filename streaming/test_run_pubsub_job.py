import pytest
from run_pubsub_job import DEFAULT_INTERVAL_SECONDS, parse_args

REQUIRED = [
    "--project",
    "demo-project",
    "--subscription",
    "demo-sub",
    "--bronze-warehouse",
    "gs://demo-bronze/lake",
    "--silver-warehouse",
    "gs://demo-silver/lake",
    "--deadletter-warehouse",
    "gs://demo-dead/lake",
    "--checkpoint",
    "gs://demo-ckpt/query1",
]


def test_default_interval_is_30_seconds_and_no_emulator() -> None:
    config = parse_args(REQUIRED)
    assert DEFAULT_INTERVAL_SECONDS == 30
    assert config.interval_seconds == 30
    assert config.emulator_host is None


def test_once_means_no_interval() -> None:
    assert parse_args([*REQUIRED, "--once"]).interval_seconds is None


def test_missing_required_argument_exits() -> None:
    with pytest.raises(SystemExit):
        parse_args(["--project", "demo-project"])


def test_zero_interval_is_rejected() -> None:
    with pytest.raises(SystemExit):
        parse_args([*REQUIRED, "--interval-seconds", "0"])


def test_warehouses_checkpoint_and_namespace_are_kept() -> None:
    config = parse_args(REQUIRED)
    assert config.warehouses == {
        "bronze": "gs://demo-bronze/lake",
        "silver": "gs://demo-silver/lake",
        "deadletter": "gs://demo-dead/lake",
    }
    assert config.checkpoint == "gs://demo-ckpt/query1"
    assert config.namespace == "clickstream"


def test_emulator_host_is_read() -> None:
    config = parse_args([*REQUIRED, "--emulator-host", "localhost:8085"])
    assert config.emulator_host == "localhost:8085"


def test_stream_dedupe_is_off_by_default() -> None:
    assert parse_args(REQUIRED).dedupe_delay_minutes is None


def test_stream_dedupe_minutes_are_read() -> None:
    assert parse_args([*REQUIRED, "--dedupe-minutes", "10"]).dedupe_delay_minutes == 10


def test_default_shuffle_partitions_is_small() -> None:
    assert parse_args(REQUIRED).shuffle_partitions == 4


def test_zero_shuffle_partitions_is_rejected() -> None:
    with pytest.raises(SystemExit):
        parse_args([*REQUIRED, "--shuffle-partitions", "0"])
