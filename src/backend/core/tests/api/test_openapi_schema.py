"""The committed OpenAPI schema, which the frontend API client is generated from."""

import json
from io import StringIO
from pathlib import Path

from django.core.management import call_command

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "api" / "openapi.json"


def test_openapi_schema_is_up_to_date():
    """The committed schema matches the API, and generating it emits no warning:
    a warning means a field or a view the schema, and so the frontend types,
    cannot describe. Run `make api-update` to regenerate it."""
    output = StringIO()
    call_command(
        "spectacular",
        "--api-version",
        "v1.0",
        "--urlconf",
        "core.urls",
        "--format",
        "openapi-json",
        "--fail-on-warn",
        stdout=output,
    )

    with SCHEMA_PATH.open(encoding="utf-8") as committed:
        assert json.loads(output.getvalue()) == json.load(committed)
