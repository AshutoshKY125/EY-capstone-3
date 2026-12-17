"""Fixtures for tests that run against the started platform through the gateway."""
import os
import secrets
import time
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

BASE = os.environ.get("GATEWAY_URL", "http://127.0.0.1:18080")


def _password() -> str:
    if "DEMO_PASSWORD" in os.environ:
        return os.environ["DEMO_PASSWORD"]
    for line in (Path(__file__).parents[1] / ".env").read_text().splitlines():
        if line.startswith("DEMO_PASSWORD="):
            return line.split("=", 1)[1]
    raise RuntimeError("DEMO_PASSWORD is not set")


class Api:
    """api("doctor1") returns an HTTP client signed in as that user; api(None) is anonymous."""

    def __init__(self):
        self._tokens, self._clients = {}, {}

    def token(self, username: str) -> str:
        if username not in self._tokens:
            response = httpx.post(f"{BASE}/v1/auth/login", json={"username": username, "password": _password()})
            response.raise_for_status()
            self._tokens[username] = response.json()["access_token"]
        return self._tokens[username]

    def raw(self, token: str | None) -> httpx.Client:
        headers = {"authorization": f"Bearer {token}"} if token else {}
        return httpx.Client(base_url=BASE, headers=headers, timeout=30)

    def __call__(self, username: str | None) -> httpx.Client:
        if username not in self._clients:
            self._clients[username] = self.raw(self.token(username) if username else None)
        return self._clients[username]


@pytest.fixture(scope="session")
def api() -> Api:
    return Api()


@pytest.fixture
def new_patient(api) -> dict:
    response = api("reception").post("/v1/patients", json={
        "name": f"Test Person {secrets.token_hex(4)}", "date_of_birth": "1990-04-12", "gender": "female",
        "phone": f"+9100{secrets.randbelow(10**8):08d}", "email": "test@example.com", "consent": True})
    assert response.status_code == 201, response.text
    return response.json()


def free_slot(api, department: str) -> str:
    for ahead in range(1, 20):
        items = api("reception").get("/v1/appointments/slots", params={
            "on": str(date.today() + timedelta(days=ahead)), "department": department}).json()["items"]
        if items:
            return items[0]["id"]
    raise AssertionError(f"No free slot in {department}")


def eventually(check, timeout: float = 20):
    """Events are asynchronous, so wait until the effect is visible."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if result := check():
            return result
        time.sleep(0.3)
    raise AssertionError("Condition was not met in time")
