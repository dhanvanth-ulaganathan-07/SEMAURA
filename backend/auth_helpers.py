"""Reusable helpers for authenticated backend tests."""

from __future__ import annotations

import json


def register_and_login(client, *, email="tester@example.com", password="Passw0rd!", name="Tester"):
    response = client.post(
        "/api/auth/register",
        data=json.dumps(
            {
                "name": name,
                "semester": "1",
                "college": "Test College",
                "department": "CS",
                "email": email,
                "password": password,
                "confirmPassword": password,
                "passwordHint": "hint",
            }
        ),
        content_type="application/json",
    )
    assert response.status_code in (200, 201), response.get_data(as_text=True)
    me = client.get("/api/auth/me")
    assert me.status_code == 200, me.get_data(as_text=True)
    return me.get_json()["user"]["id"]


def login(client, identifier, password):
    response = client.post(
        "/api/auth/login",
        data=json.dumps({"identifier": identifier, "password": password}),
        content_type="application/json",
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()["user"]