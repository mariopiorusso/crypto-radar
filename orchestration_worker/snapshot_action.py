"""Fixed snapshot operation, kept on this PC only; no email-provided commands, paths or destinations."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from datetime import datetime, timezone


def requested(text):
    from workflow import instruction_text
    text = instruction_text(text)
    subject=text.splitlines()[0] if text else ''
    return bool(re.fullmatch(r'Subject: \[CRADAR TASK\] SNAPSHOT(?:-[A-Za-z0-9_-]+)?',subject,re.I)
                or re.search(r'^ACTION:[ \t]*(?:ANALYSIS_)?SNAPSHOT[ \t]*$',text,re.M)
                or re.search(r'(?im)^\s*(?:Create|Generate|Export)\b[^\n]*\bcrypto_radar\.analysis_snapshot\b', text))


def run(cfg,task,facts):
    key=hashlib.sha256(task['gmail_message_id'].encode()).hexdigest()
    command=[str(Path(cfg['repository'])/'.venv/Scripts/python.exe'),'-B',str(Path(__file__).resolve()),key]
    try:
        from windows_job import Job
        with Job() as job:
            with subprocess.Popen(command,cwd=cfg['repository'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as process:
                job.assign(process)
                try:
                    stdout, _ = process.communicate(timeout=7200)
                except subprocess.TimeoutExpired:
                    process.kill()
                    raise
                returncode = process.returncode
        data=json.loads(stdout)
        if returncode or not data.get('success'):
            raise RuntimeError(data.get('error','Snapshot failed'))
        summary=json.dumps(data,indent=2)
        report={k:facts[k] for k in ('repository_detected','branch','head','test_status','github_access_status')}
        return dict(exit_code=0,stdout=json.dumps(report|{'summary':summary,'outcome':'COMPLETED'}),stderr='',facts=facts)
    except Exception as exc:
        detail=str(exc) if isinstance(exc,(ValueError,RuntimeError,subprocess.TimeoutExpired)) else type(exc).__name__
        return dict(exit_code=1,stdout='',stderr=type(exc).__name__,facts=facts,
                    failure_summary='Analysis snapshot failed or timed out: '+detail+'. Check progress.json before retrying; snapshots are kept on this PC only.')




def verify_local(state):
    """Re-hash the kept snapshot so a reused result never points at a changed or missing file."""
    from crypto_radar.drive_report import checksums
    path=Path(state['local_db_path'])
    if not path.exists() or checksums(path)[0] != state['sha256']:
        raise ValueError('Local snapshot verification failed: file missing or changed')
    return state


def create_snapshot(root,key):
    """Export a verified analysis snapshot and keep it on this PC (no ZIP, no Drive upload)."""
    import sqlite3
    from contextlib import closing
    from crypto_radar.weekly_report import save_state
    from crypto_radar.analysis_snapshot import export_snapshot
    from crypto_radar.drive_report import checksums
    from crypto_radar.operational import process_lock
    directory=root/'orchestration_worker'/'snapshots'/key
    directory.mkdir(parents=True,exist_ok=True)
    state_path=directory/'result.json'
    # One approved export at a time, even for different request IDs.
    with process_lock(root/'orchestration_worker'/'analysis-export'), process_lock(directory/'snapshot'):
        state=json.loads(state_path.read_text()) if state_path.exists() else None
        if state is not None:
            if state.get('exporter') != 'crypto_radar.analysis_snapshot':
                raise ValueError('Wrong workflow: legacy full-database snapshot cannot be reused')
            if state.get('success') and state.get('status')=='local':
                return verify_local(state)
            if state.get('success'):
                return state  # Completed earlier under the old Drive-upload workflow.
            raise ValueError('Unfinished snapshot from the old Drive-upload workflow; use a new request')
        stamp=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H%M%S.%fZ')
        output=directory/('crypto-radar-analysis-'+stamp+'.db')
        save_state(directory/'progress.json',dict(stage='analysis_export',started_utc=stamp))
        def record_progress(update):
            save_state(directory/'progress.json',update)
            with (directory/'progress.jsonl').open('a',encoding='utf-8') as history:
                history.write(json.dumps(update)+'\n')
        try:
            exported=export_snapshot(root/'data'/'crypto_radar.db',output,history_days=84,zipped=False,
                progress=record_progress)
        except Exception as exc:
            progress_path=directory/'progress.json'
            last=json.loads(progress_path.read_text())
            save_state(progress_path,dict(stage='failed',failed_stage=last.get('stage'),
                last_progress=last,error=type(exc).__name__))
            raise
        path=Path(exported['path'])
        record_progress(dict(stage='verification',updated_utc=datetime.now(timezone.utc).isoformat()))
        # Independent check of the published file, separate from the exporter's own checks.
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as check:
            if check.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise ValueError('Snapshot quick_check failed')
        sha,md5=checksums(path)
        cutoff=datetime.fromisoformat(exported['cutoff_reference_utc']).astimezone(timezone.utc)
        manifest=dict(filename=path.name,local_path=str(path),size=path.stat().st_size,sha256=sha,
                      cutoff_utc=cutoff.strftime('%Y-%m-%dT%H:%M:%SZ'),export_metadata=exported,
                      verification='Exporter integrity, quick, foreign-key and relationship checks; '
                                   'independent quick_check of the kept file; SHA-256 recorded',
                      delivery='Kept on this PC only; not zipped or uploaded')
        manifest_path=directory/'manifest.json'
        save_state(manifest_path,manifest)
        state=dict(filename=path.name,timestamp=stamp,cutoff_utc=manifest['cutoff_utc'],local_db_path=str(path),
                   size=manifest['size'],exporter='crypto_radar.analysis_snapshot',export_metadata=exported,
                   sha256=sha,md5=md5,integrity='Exporter SQLite integrity, quick, foreign-key and relationship checks: ok; '
                   'independent quick_check: ok',status='local',success=True,
                   manifest=dict(filename='manifest.json',local_path=str(manifest_path),
                                 sha256=checksums(manifest_path)[0]))
        save_state(state_path,state)
        save_state(directory/'progress.json',dict(stage='complete',timestamp=stamp))
        return state


if __name__=='__main__':
    import sys
    root=Path(__file__).resolve().parent.parent
    sys.path.insert(0,str(root))
    try:
        if len(sys.argv)!=2 or not re.fullmatch('[a-f0-9]{64}',sys.argv[1]):
            raise ValueError('Invalid operation key')
        from dotenv import load_dotenv
        load_dotenv(root/'.env')
        print(json.dumps(create_snapshot(root,sys.argv[1])))
    except Exception as exc:
        detail=str(exc) if isinstance(exc,(ValueError,TimeoutError,FileNotFoundError)) else type(exc).__name__
        print(json.dumps({'success':False,'error':detail}))
        sys.exit(1)