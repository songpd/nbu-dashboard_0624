# NBU 10.4 REST API를 호출해 JOBS/FETB 원본 데이터를 가져오는 클라이언트
import httpx

JOBS_PATH = "/netbackup/admin/jobs"
FETB_PATH = "/netbackup/catalog/client-fetb"  # 실 환경 검증 후 확정 (Task 8 참고)


class NbuClient:
    def __init__(self, base_host: str, api_key: str, verify: bool = False, transport=None):
        self.base_host = base_host
        self._client = httpx.Client(
            base_url=f"https://{base_host}:1556",
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            verify=verify,
            timeout=60.0,
            transport=transport,
        )

    @staticmethod
    def _extract(payload: dict) -> list[dict]:
        return payload.get("data", {}).get("report_details", {}).get("reportData", []) or []

    def fetch_jobs(self, page_limit: int = 1000) -> list[dict]:
        rows: list[dict] = []
        params = {"page[limit]": page_limit}
        resp = self._client.get(JOBS_PATH, params=params)
        resp.raise_for_status()
        rows.extend(self._extract(resp.json()))
        return rows

    def fetch_fetb(self) -> list[dict]:
        resp = self._client.get(FETB_PATH)
        resp.raise_for_status()
        return self._extract(resp.json())

    def close(self):
        self._client.close()
