import pytest
from pubsub_source import DEFAULT_GATHER_MODE, build_pubsub_options


def test_options_acknowledge_after_commit_and_have_no_emulator_by_default() -> None:
    options = build_pubsub_options("demo-project", "demo-sub")
    assert options["projectId"] == "demo-project"
    assert options["subscription"] == "demo-sub"
    assert options["ackMode"] == "afterCommit"
    assert "emulatorHost" not in options


def test_options_include_the_emulator_host_when_given() -> None:
    options = build_pubsub_options("demo-project", "demo-sub", "localhost:8085")
    assert options["emulatorHost"] == "localhost:8085"


def test_options_gather_immediately_by_default() -> None:
    options = build_pubsub_options("demo-project", "demo-sub")
    assert DEFAULT_GATHER_MODE == "immediate"
    assert options["gatherMode"] == "immediate"


def test_options_accept_the_batch_gather_mode() -> None:
    options = build_pubsub_options("demo-project", "demo-sub", gather_mode="batch")
    assert options["gatherMode"] == "batch"


def test_unknown_gather_mode_is_rejected() -> None:
    with pytest.raises(ValueError, match="gather_mode"):
        build_pubsub_options("demo-project", "demo-sub", gather_mode="fast")
