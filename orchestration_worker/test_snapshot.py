import tempfile
import json
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import sqlite3
from contextlib import closing
import zipfile
import snapshot_action as action


class SnapshotTests(unittest.TestCase):
    def test_snapshot_queue_finds_only_first_eligible_ready_request(self):
        import snapshot_queue
        from openpyxl import Workbook
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Requests"
        sheet.append(["request_id","priority","queue_order","status","assigned_to","attempt_count","max_attempts"])
        sheet.append(["BACKLOG","P0",1,"BACKLOG","",0,2])
        sheet.append(["LATER","P2",20,"READY","",0,2])
        sheet.append(["FIRST","P1",30,"READY","",0,2])
        sheet.append(["CLAIMED","P0",1,"READY","worker",0,2])
        found = snapshot_queue.find_request(workbook)
        self.assertIsNotNone(found)
        self.assertEqual(found[3], "FIRST")

    def test_legacy_export_state_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            directory=root/'orchestration_worker'/'snapshots'/('a'*64)
            directory.mkdir(parents=True)
            (directory/'result.json').write_text(json.dumps(dict(filename='old.zip')))
            with self.assertRaisesRegex(ValueError,'legacy'):
                action.create_snapshot(root,'a'*64)

    def test_export_failure_records_last_stage(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            def failed_export(*args,**kwargs):
                kwargs['progress'](dict(stage='backup',copied_pages=10,restart_indications=2))
                raise TimeoutError('fixture deadline')
            with patch('crypto_radar.drive_report.DriveClient') as factory, \
                 patch('crypto_radar.analysis_snapshot.export_snapshot',side_effect=failed_export):
                with self.assertRaises(TimeoutError):
                    action.create_snapshot(root,'c'*64)
                directory=root/'orchestration_worker'/'snapshots'/('c'*64)
                progress=json.loads((directory/'progress.json').read_text())
                self.assertEqual(progress['failed_stage'],'backup')

                self.assertEqual(progress['last_progress']['restart_indications'],2)
                self.assertTrue((directory/'progress.jsonl').exists())
                factory.assert_not_called()  # local-only: Drive is never touched

    def test_timeout_kills_child_and_reports_failure(self):
        import subprocess
        facts=dict(repository_detected=True,branch='test',head='head',test_status='fixture',github_access_status='offline')
        with patch('windows_job.Job') as job, patch.object(action.subprocess,'Popen') as popen:
            process=popen.return_value.__enter__.return_value
            process.communicate.side_effect=subprocess.TimeoutExpired('snapshot',7200)
            result=action.run({'repository':'C:/fixture'},{'gmail_message_id':'message'},facts)
            self.assertEqual(result['exit_code'],1)
            process.communicate.assert_called_once_with(timeout=7200)
            process.kill.assert_called_once()
            job.return_value.__enter__.return_value.assign.assert_called_once_with(process)

    def test_explicit_routing(self):
        self.assertTrue(action.requested('Subject: [CRADAR TASK] SNAPSHOT-001\n\ncreate it'))
        self.assertTrue(action.requested('Subject: [CRADAR TASK] question\nACTION: SNAPSHOT\n'))
        self.assertTrue(action.requested('Create a fresh research export using the existing crypto_radar.analysis_snapshot analysis exporter, not the weekly-report workflow.'))
        self.assertTrue(action.requested('ACTION: ANALYSIS_SNAPSHOT'))
        self.assertFalse(action.requested('> Create using crypto_radar.analysis_snapshot'))
        for text in ('Subject: Re: [CRADAR TASK] SNAPSHOT-001','What is a snapshot?', 'Subject: [CRADAR TASK] delete everything'):
            self.assertFalse(action.requested(text))

    def test_local_snapshot_is_verified_kept_and_reused(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/'data').mkdir()
            (root/'crypto_radar/intelligence').mkdir(parents=True)
            (root/'config.yaml').write_text('test: true')
            (root/'crypto_radar/intelligence/statistical.py').write_text('# test')
            from crypto_radar.db import connect
            with closing(connect(root/'data/crypto_radar.db')) as db:
                db.commit()
            before=(root/'data/crypto_radar.db').read_bytes()
            with patch('crypto_radar.drive_report.DriveClient') as drive, \
                 patch('socket.socket.connect',side_effect=AssertionError('offline')):
                first=action.create_snapshot(root,'a'*64)
                second=action.create_snapshot(root,'a'*64)
            drive.assert_not_called()
            self.assertEqual(first,second)
            self.assertTrue(first['success'])
            self.assertEqual(first['status'],'local')
            kept=Path(first['local_db_path'])
            self.assertTrue(kept.exists())
            self.assertEqual(kept.suffix,'.db')
            self.assertFalse(list(kept.parent.glob('*.zip')))
            with closing(sqlite3.connect(kept)) as check:
                self.assertEqual(check.execute('PRAGMA quick_check').fetchall(),[('ok',)])
            self.assertRegex(first['cutoff_utc'],r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
            manifest=json.loads(Path(first['manifest']['local_path']).read_text())
            self.assertEqual(manifest['sha256'],first['sha256'])
            self.assertEqual(first['export_metadata']['integrity_check'],'ok')
            self.assertEqual(before,(root/'data/crypto_radar.db').read_bytes())
            kept.write_bytes(b'changed after export')
            with self.assertRaisesRegex(ValueError,'verification'):
                action.create_snapshot(root,'a'*64)
