"""Poll and claim Crypto Radar snapshot requests in the Google Sheets queue workbook."""

import hashlib
import io
import json
import logging
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from openpyxl import load_workbook


QUEUE_FILE_ID = "1A6sjSSOE7uPRsgFx6L5xtAlMgBvOzwqu"
QUEUE_OWNER = "Crypto Radar snapshot automation"
LEASE = timedelta(minutes=15)
HEARTBEAT_SECONDS = 300
# Google access tokens last about an hour; exports take hours, so renew well before expiry.
AUTH_MAX_AGE_SECONDS = 40 * 60
WRITE_ATTEMPTS = 3
METADATA = {"fields": "id,name,mimeType,trashed,capabilities(canEdit),version,modifiedTime",
            "supportsAllDrives": "true"}

LOG = logging.getLogger("snapshot_queue")
# The heartbeat thread and the main thread share one Drive session.
DRIVE_LOCK = threading.RLock()


class QueueConflict(Exception):
    """The workbook changed on Drive after it was read."""


def utc_now(now=None):
    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def utc_text(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def headers(sheet):
    first_row = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True))
    return {str(value).strip(): index for index, value in enumerate(first_row)
            if value is not None}


def authorize(client, force=False):
    """Renew the Drive access token when it may be close to expiring."""
    renewed = getattr(client, "queue_authorized_at", None)
    if force or renewed is None or time.monotonic() - renewed > AUTH_MAX_AGE_SECONDS:
        client.refresh_authorization()
        client.queue_authorized_at = time.monotonic()


def queue_metadata(client):
    metadata = client.get("files/" + QUEUE_FILE_ID, METADATA)
    if metadata.get("trashed") or not metadata.get("capabilities", {}).get("canEdit"):
        raise ValueError("Snapshot queue workbook is missing or not writable")
    return metadata


def download_queue(client):
    """Return the workbook's Drive metadata (including its version) and content."""
    with DRIVE_LOCK:
        authorize(client)
        metadata = queue_metadata(client)
        response = client.session.get(
            "https://www.googleapis.com/drive/v3/files/" + QUEUE_FILE_ID,
            params={"alt": "media", "supportsAllDrives": "true"}, timeout=60)
        response.raise_for_status()
        return metadata, response.content


def save_queue(client, workbook, version, reason):
    """Upload the workbook if Drive still holds the version it was read from; return the new version.

    The Drive file keeps its name. Drive has no conditional content update, so the version is
    re-checked immediately before upload to keep the conflict window small.
    """
    from crypto_radar.drive_report import checksums
    with DRIVE_LOCK, tempfile.TemporaryDirectory(prefix="snapshot-queue-") as folder:
        authorize(client)
        staged = Path(folder) / ("snapshot-queue-" + reason + ".xlsx")
        workbook.save(staged)
        sha, _ = checksums(staged)
        current = queue_metadata(client)["version"]
        if str(current) != str(version):
            raise QueueConflict(f"Snapshot queue changed on Drive ({version} -> {current}) before {reason}")
        remote = client.update_file(QUEUE_FILE_ID, staged, sha)
        if remote.get("id") != QUEUE_FILE_ID or remote.get("trashed"):
            raise ValueError("Snapshot queue workbook update readback failed")
        new_version = queue_metadata(client)["version"]
        LOG.info("Saved snapshot queue (%s): version %s -> %s", reason, version, new_version)
        return new_version


def load_queue(download):
    return load_workbook(io.BytesIO(download), data_only=False)


def find_request(workbook):
    sheet = workbook["Requests"]
    names = headers(sheet)
    required = {"request_id", "priority", "queue_order", "status",
                "assigned_to", "attempt_count", "max_attempts"}
    missing = required - set(names)
    if missing:
        raise ValueError("Snapshot queue Requests headers missing: " + ", ".join(sorted(missing)))
    eligible = []
    for row_number in range(2, sheet.max_row + 1):
        values = {name: sheet.cell(row=row_number, column=index + 1).value
                  for name, index in names.items()}
        status = str(values.get("status") or "").strip().upper()
        assigned = str(values.get("assigned_to") or "").strip()
        try:
            attempts = int(values.get("attempt_count") or 0)
            maximum = int(values.get("max_attempts") or 0)
        except (TypeError, ValueError):
            continue
        if status == "READY" and not assigned and attempts < maximum:
            priority = str(values.get("priority") or "P9").upper()
            priority_number = int(priority[1]) if priority.startswith("P") and len(priority) == 2 and priority[1:].isdigit() else 9
            try:
                queue_order = int(values.get("queue_order") or 2147483647)
            except (TypeError, ValueError):
                queue_order = 2147483647
            eligible.append((priority_number, queue_order, row_number, str(values["request_id"])))
    if not eligible:
        return None
    _, _, row_number, request_id = min(eligible)
    return sheet, names, row_number, request_id


def find_row(sheet, names, request_id):
    for row_number in range(2, sheet.max_row + 1):
        if str(sheet.cell(row=row_number, column=names["request_id"] + 1).value or "") == request_id:
            return row_number
    return None


def cell(sheet, names, row_number, name):
    return sheet.cell(row=row_number, column=names[name] + 1).value


def set_values(sheet, names, row_number, values):
    for name, value in values.items():
        if name not in names:
            continue
        sheet.cell(row=row_number, column=names[name] + 1).value = value


def claim_request(client, now=None):
    now = utc_now(now)
    with DRIVE_LOCK:
        metadata, content = download_queue(client)
        workbook = load_queue(content)
        found = find_request(workbook)
        if found is None:
            return None
        sheet, names, row_number, request_id = found
        set_values(sheet, names, row_number, {
            "status": "CLAIMED",
            "assigned_to": QUEUE_OWNER,
            "claimed_at_utc": utc_text(now),
            "lease_until_utc": utc_text(now + LEASE),
            "attempt_count": int(cell(sheet, names, row_number, "attempt_count") or 0) + 1,
            "updated_at_utc": utc_text(now),
        })
        version = save_queue(client, workbook, metadata["version"], "claim")
        set_values(sheet, names, row_number, {
            "status": "IN_PROGRESS",
            "started_at_utc": utc_text(now),
            "heartbeat_at_utc": utc_text(now),
            "lease_until_utc": utc_text(now + LEASE),
            "updated_at_utc": utc_text(now),
        })
        save_queue(client, workbook, version, "progress")
        LOG.info("Claimed snapshot request %s", request_id)
        return request_id


def update_request(client, request_id, values, reason, require_status=None):
    """Write values to one request row from a fresh copy, retrying if the workbook changes meanwhile."""
    for attempt in range(1, WRITE_ATTEMPTS + 1):
        with DRIVE_LOCK:
            metadata, content = download_queue(client)
            workbook = load_queue(content)
            sheet = workbook["Requests"]
            names = headers(sheet)
            row_number = find_row(sheet, names, request_id)
            if row_number is None:
                raise ValueError(f"Snapshot request {request_id} disappeared from workbook")
            status = str(cell(sheet, names, row_number, "status") or "").strip().upper()
            if require_status and status not in require_status:
                LOG.warning("Skipped %s for %s: status is %s", reason, request_id, status or "blank")
                return False
            set_values(sheet, names, row_number, values)
            try:
                save_queue(client, workbook, metadata["version"], reason)
                return True
            except QueueConflict:
                LOG.warning("Snapshot queue changed during %s (attempt %d/%d); re-reading",
                            reason, attempt, WRITE_ATTEMPTS)
    raise QueueConflict(f"Snapshot queue kept changing during {reason}")


def heartbeat_request(client, request_id, stop_event, interval_seconds=HEARTBEAT_SECONDS, now=None):
    """Renew the lease until stopped; a failed heartbeat is logged and retried next interval."""
    while not stop_event.wait(interval_seconds):
        current = utc_now(now)
        try:
            update_request(client, request_id, {
                "heartbeat_at_utc": utc_text(current),
                "lease_until_utc": utc_text(current + LEASE),
                "updated_at_utc": utc_text(current),
            }, "heartbeat", require_status={"IN_PROGRESS"})
        except Exception:
            LOG.exception("Snapshot queue heartbeat failed for %s", request_id)


def complete_request(client, request_id, state, now=None):
    now = utc_now(now)
    manifest = state.get("manifest") or {}
    # Snapshots stay on this PC, so the "URL" columns hold the local manifest path.
    manifest_url = manifest.get("local_path") or manifest.get("web_view_link") or ""
    update_request(client, request_id, {
        "status": "IN_REVIEW",
        "actual_cutoff_utc": state.get("cutoff_utc") or state.get("timestamp"),
        "manifest_url": manifest_url,
        "report_url": manifest_url,
        "result_summary": ("Verified snapshot kept on this PC (not uploaded): "
                           + str(state.get("local_db_path") or "") + "; SHA-256 "
                           + str(state.get("sha256") or "")),
        "finished_at_utc": utc_text(now),
        "updated_at_utc": utc_text(now),
    }, "complete")


def fail_request(client, request_id, error, now=None):
    now = utc_now(now)
    update_request(client, request_id, {
        "status": "FAILED",
        "last_error": error[:2000],
        "finished_at_utc": utc_text(now),
        "updated_at_utc": utc_text(now),
    }, "failed")


def process_queue(root):
    from crypto_radar.drive_report import DriveClient
    from orchestration_worker.snapshot_action import create_snapshot

    with DriveClient() as client:
        client.queue_authorized_at = time.monotonic()
        request_id = claim_request(client)
        if request_id is None:
            return {"success": True, "action": "none", "request_id": None}
        stop_event = threading.Event()
        heartbeat = threading.Thread(
            target=heartbeat_request, args=(client, request_id, stop_event),
            daemon=True)
        heartbeat.start()
        try:
            operation_key = hashlib.sha256(("snapshot-queue:" + request_id).encode()).hexdigest()
            state = create_snapshot(Path(root), operation_key)
        except Exception as exc:
            LOG.exception("Snapshot %s failed", request_id)
            stop_event.set()
            heartbeat.join(timeout=120)
            try:
                fail_request(client, request_id, str(exc))
            except Exception:
                LOG.exception("Could not record failure of %s in the workbook", request_id)
            return {"success": False, "action": "failed", "request_id": request_id,
                    "error": type(exc).__name__}
        stop_event.set()
        heartbeat.join(timeout=120)
        try:
            complete_request(client, request_id, state)
        except Exception as exc:
            # The snapshot itself succeeded; never mark it FAILED because the workbook write did not.
            LOG.exception("Snapshot %s uploaded but its workbook completion was not recorded", request_id)
            return {"success": False, "action": "complete_not_recorded", "request_id": request_id,
                    "error": type(exc).__name__, "manifest": state.get("manifest")}
        LOG.info("Snapshot %s completed and set to IN_REVIEW", request_id)
        return {"success": True, "action": "completed", "request_id": request_id, "state": state}


def configure_logging(root):
    from logging.handlers import RotatingFileHandler
    folder = Path(root) / "orchestration_worker" / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "snapshot-queue.log", maxBytes=1_000_000,
                                  backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


if __name__ == "__main__":
    import sys
    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root))
    from dotenv import load_dotenv
    load_dotenv(root / ".env")
    configure_logging(root)
    try:
        result = process_queue(root)
    except Exception:
        LOG.exception("Snapshot queue poll failed")
        raise
    if result.get("action") != "none":
        LOG.info("Result: %s", json.dumps({k: v for k, v in result.items() if k != "state"}, default=str))
    print(json.dumps(result, ensure_ascii=False, default=str))
