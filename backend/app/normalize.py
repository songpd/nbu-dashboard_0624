# NBU API의 단문자 키 응답을 DB 컬럼 dict로 변환하는 순수 함수 모듈
from datetime import datetime, timezone


def _ms_to_dt(value) -> datetime | None:
    if value in (None, "", 0):
        return None
    return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)


def _parse_error_code(value) -> int | None:
    if value in (None, ""):
        return None
    try:
        code = int(value)
    except (TypeError, ValueError):
        return None
    return code if code != 0 else None


def normalize_job(raw: dict, collected_at: datetime) -> dict:
    error_code = _parse_error_code(raw.get("J"))
    return {
        "job_id": int(raw["A"]),
        "schedule_name": raw.get("Q") or None,
        "client_name": raw.get("R") or None,
        "policy_name": raw.get("B") or None,
        "master_server": raw["N"],
        "start_time": _ms_to_dt(raw.get("K")),
        "end_time": _ms_to_dt(raw.get("L")),
        "data_size_kb": int(raw["X"]) if raw.get("X") not in (None, "") else None,
        "error_code": error_code,
        "error_message": raw.get("T") or None,
        "backup_path": raw.get("O") or None,
        "is_failed": error_code is not None,
        "collected_at": collected_at,
    }


def normalize_fetb(raw: dict, collected_at: datetime) -> dict:
    fetb = raw.get("clientusedfetb")
    return {
        "client_name": raw["client_name"],
        "source_internal_name": raw.get("source_internal_name") or None,
        "master_server": raw.get("primary_server") or None,
        "fetb_bytes": int(fetb) if fetb is not None else None,
        "collected_at": collected_at,
    }
