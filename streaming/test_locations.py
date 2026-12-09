from pathlib import Path

from locations import join_location


def test_gcs_url_keeps_its_double_slash() -> None:
    assert join_location("gs://bucket/out", "valid", "batch_id=3") == (
        "gs://bucket/out/valid/batch_id=3"
    )


def test_extra_slashes_on_a_url_are_ignored() -> None:
    assert join_location("gs://bucket/out/", "/valid/") == "gs://bucket/out/valid"


def test_local_path_object_is_joined() -> None:
    assert join_location(Path("/tmp/out"), "valid") == "/tmp/out/valid"


def test_local_string_is_joined() -> None:
    assert join_location("/tmp/out", "dead_letter", "batch_id=0") == (
        "/tmp/out/dead_letter/batch_id=0"
    )
