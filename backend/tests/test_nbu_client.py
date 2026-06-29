import httpx
from app.nbu_client import NbuClient


def _resp(records):
    return {"status": "success", "data": {"report_details": {"reportData": records}}}


def test_fetch_jobs_extracts_report_data():
    def handler(request):
        return httpx.Response(200, json=_resp([{"A": 1, "N": "onsitenba"}]))

    client = NbuClient("onsitenba", "tok", transport=httpx.MockTransport(handler))
    rows = client.fetch_jobs()
    assert rows == [{"A": 1, "N": "onsitenba"}]


def test_fetch_jobs_sends_auth_header():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json=_resp([]))

    client = NbuClient("onsitenba", "tok123", transport=httpx.MockTransport(handler))
    client.fetch_jobs()
    assert seen["auth"] == "Bearer tok123"


def test_fetch_fetb_extracts_report_data():
    def handler(request):
        return httpx.Response(200, json=_resp([{"client_name": "c1"}]))

    client = NbuClient("onsitenba", "tok", transport=httpx.MockTransport(handler))
    rows = client.fetch_fetb()
    assert rows == [{"client_name": "c1"}]
