import json
from datetime import datetime, timezone
from pathlib import Path
from app.normalize import normalize_job, normalize_fetb

FIX = Path(__file__).parent / "fixtures"
COLLECTED = datetime(2026, 6, 21, 19, 0, tzinfo=timezone.utc)


def test_normalize_job_success_record():
    raw = json.loads((FIX / "jobs_sample.json").read_text())[0]
    out = normalize_job(raw, COLLECTED)
    assert out["job_id"] == 1473682
    assert out["client_name"] == "ADX-V1-H"
    assert out["policy_name"] == "ADX-V1-H_MSSQL"
    assert out["master_server"] == "onsitenba"
    assert out["data_size_kb"] == 140000
    assert out["error_code"] is None
    assert out["is_failed"] is False
    assert out["start_time"] == datetime.fromtimestamp(1782036019, tz=timezone.utc)
    assert out["collected_at"] == COLLECTED


def test_normalize_job_failed_record():
    raw = json.loads((FIX / "jobs_sample.json").read_text())[1]
    out = normalize_job(raw, COLLECTED)
    assert out["error_code"] == 58
    assert out["error_message"] == "can't connect to client"
    assert out["is_failed"] is True


def test_normalize_fetb_record():
    raw = json.loads((FIX / "fetb_sample.json").read_text())[0]
    out = normalize_fetb(raw, COLLECTED)
    assert out["client_name"] == "sys-plc-052"
    assert out["source_internal_name"] == "SYS-PLC-052"
    assert out["master_server"] == "onsitenbua5"
    assert out["fetb_bytes"] == 1401400002  # float → int 절삭
    assert out["collected_at"] == COLLECTED
