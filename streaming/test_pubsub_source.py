from pubsub_source import build_pubsub_options


def test_options_acknowledge_after_commit_and_have_no_emulator_by_default() -> None:
    options = build_pubsub_options("demo-project", "demo-sub")
    assert options["projectId"] == "demo-project"
    assert options["subscription"] == "demo-sub"
    assert options["ackMode"] == "afterCommit"
    assert "emulatorHost" not in options


def test_options_include_the_emulator_host_when_given() -> None:
    options = build_pubsub_options("demo-project", "demo-sub", "localhost:8085")
    assert options["emulatorHost"] == "localhost:8085"
