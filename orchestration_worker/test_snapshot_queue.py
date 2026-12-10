import io
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from openpyxl import Workbook, load_workbook

import snapshot_queue as queue

HEADERS = ["request_id", "priority", "queue_order", "status", "assigned_to", "attempt_count",
           "max_attempts", "claimed_at_utc", "lease_until_utc", "started_at_utc", "heartbeat_at_utc",
           "finished_at_utc", "actual_cutoff_utc", "manifest_url", "report_url", "result_summary",
           "last_error", "updated_at_utc"]


def workbook_bytes(status="READY", assigned=""):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Requests"
    sheet.append(HEADERS)
    row = dict.fromkeys(HEADERS)
    row.update(request_id="REQ-1", priority="P1", queue_order=10, status=status,
               assigned_to=assigned, attempt_count=0, max_attempts=2)
    sheet.append([row[h] for h in HEADERS])
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


class Response:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass


class FakeDrive:
    """In-memory stand-in for DriveClient holding one versioned workbook."""

    def __init__(self, content):
        self.content = content
        self.version = 1
        self.refreshes = 0
        self.uploaded_names = []
        self.session = self
        self.metadata_calls = 0
        self.bump_on_metadata_call = set()

    def refresh_authorization(self):
        self.refreshes += 1

    def get(self, resource, params=None, timeout=None):
        if resource.startswith("http"):
            return Response(self.content)
        self.metadata_calls += 1
        if self.metadata_calls in self.bump_on_metadata_call:
            self.version += 1  # simulate another writer saving between our read and our upload
        return {"id": queue.QUEUE_FILE_ID, "version": str(self.version), "trashed": False,
                "capabilities": {"canEdit": True}}


    def update_file(self, file_id, path, sha256, name=None):
        self.uploaded_names.append(name)
        self.content = Path(path).read_bytes()
        self.version += 1
        return {"id": file_id, "trashed": False}

    def row(self):
        sheet = load_workbook(io.BytesIO(self.content))["Requests"]
        names = queue.headers(sheet)
        return {name: sheet.cell(row=2, column=index + 1).value for name, index in names.items()}


class SnapshotQueueTests(unittest.TestCase):
    def test_claim_keeps_drive_name_and_sets_in_progress(self):
        drive = FakeDrive(workbook_bytes())
        self.assertEqual(queue.claim_request(drive), "REQ-1")
        self.assertEqual(drive.row()["status"], "IN_PROGRESS")
        self.assertEqual(drive.row()["attempt_count"], 1)
        self.assertEqual(drive.uploaded_names, [None, None])

    def test_save_refuses_when_drive_version_changed(self):
        drive = FakeDrive(workbook_bytes())
        _, content = queue.download_queue(drive)
        drive.version += 1  # someone else saved meanwhile
        with self.assertRaises(queue.QueueConflict):
            queue.save_queue(drive, queue.load_queue(content), "1", "test")
        self.assertEqual(drive.uploaded_names, [])

    def test_update_request_retries_after_conflict(self):
        drive = FakeDrive(workbook_bytes("IN_PROGRESS", queue.QUEUE_OWNER))
        drive.bump_on_metadata_call = {2}  # call 1 = first read, call 2 = pre-upload check
        queue.complete_request(drive, "REQ-1", {"cutoff_utc": "2026-12-09T16:24:31Z",
                                                "local_db_path": "C:/snap/x.db", "sha256": "abc",
                                                "manifest": {"local_path": "C:/snap/manifest.json"}})
        self.assertEqual(drive.row()["status"], "IN_REVIEW")
        self.assertEqual(drive.row()["actual_cutoff_utc"], "2026-12-09T16:24:31Z")
        self.assertEqual(drive.row()["manifest_url"], "C:/snap/manifest.json")

    def test_authorization_renewed_after_max_age(self):
        drive = FakeDrive(workbook_bytes())
        queue.authorize(drive)
        self.assertEqual(drive.refreshes, 1)
        queue.authorize(drive)
        self.assertEqual(drive.refreshes, 1)
        drive.queue_authorized_at -= queue.AUTH_MAX_AGE_SECONDS + 1
        queue.authorize(drive)
        self.assertEqual(drive.refreshes, 2)

    def test_heartbeat_keeps_renewing_until_stopped(self):
        drive = FakeDrive(workbook_bytes("IN_PROGRESS", queue.QUEUE_OWNER))
        stop = threading.Event()
        calls = []

        def fake_update(*args, **kwargs):
            calls.append(args)
            if len(calls) == 3:
                stop.set()
            return True

        with patch.object(queue, "update_request", side_effect=fake_update):
            queue.heartbeat_request(drive, "REQ-1", stop, interval_seconds=0)
        self.assertEqual(len(calls), 3)

    def test_heartbeat_skips_rows_no_longer_in_progress(self):
        drive = FakeDrive(workbook_bytes("DONE", queue.QUEUE_OWNER))
        self.assertFalse(queue.update_request(drive, "REQ-1", {"heartbeat_at_utc": "x"}, "heartbeat",
                                              require_status={"IN_PROGRESS"}))
        self.assertIsNone(drive.row()["heartbeat_at_utc"])


if __name__ == "__main__":
    unittest.main()
