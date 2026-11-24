from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.rag.app import security


def test_role_and_subject_api_key_parsing(monkeypatch):
    monkeypatch.setattr(
        security,
        "get_settings",
        lambda: SimpleNamespace(
            auth_required=True,
            api_keys="reader:analyst-a=read-secret,admin:service=admin-secret",
        ),
    )
    principals = security.parse_api_keys()
    assert principals["read-secret"].role == "reader"
    assert principals["read-secret"].subject == "analyst-a"
    assert principals["admin-secret"].role == "admin"


def test_admin_route_rejects_reader_key(monkeypatch):
    monkeypatch.setattr(
        security,
        "get_settings",
        lambda: SimpleNamespace(auth_required=True, api_keys="reader:analyst-a=read-secret"),
    )
    with pytest.raises(HTTPException) as error:
        security.require_role("admin")("Bearer read-secret")
    assert error.value.status_code == 403
