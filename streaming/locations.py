"""Join storage locations that are local paths or gs:// URLs (ticket #88).

pathlib turns gs://bucket/x into gs:/bucket/x (one slash is lost), which Spark and the GCS
connector cannot find. URLs are therefore joined as plain text; local paths use pathlib.
"""

from pathlib import Path

Location = str | Path
URL_MARKER = "://"


def join_location(base: Location, *parts: str) -> str:
    """Append parts to a base location and return it as text. Extra slashes are ignored."""
    if isinstance(base, str) and URL_MARKER in base:
        pieces = [base.rstrip("/"), *(part.strip("/") for part in parts)]
        return "/".join(pieces)
    return str(Path(base).joinpath(*parts))
