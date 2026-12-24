import os

import httpx
import pytest

# A suíte só observa a borda. O provider é tocado uma única vez, para garantir modo normal.
BASE_URL = os.environ.get("HELPDESK_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_ADMIN_URL", "http://localhost:8090")


@pytest.fixture(scope="session", autouse=True)
def provider_in_normal_mode():
    httpx.post(f"{PROVIDER_URL}/admin/reset").raise_for_status()


@pytest.fixture(scope="session")
def client():
    # Acima dos 30 s da borda, para que um 504 apareça como resposta e não como erro do cliente.
    with httpx.Client(base_url=BASE_URL, timeout=35) as http_client:
        yield http_client
