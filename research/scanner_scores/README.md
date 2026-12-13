# Scanner scores: do pre_score and AI surge_score predict returns after costs?

Offline research on CRADAR-SNAPSHOT-002 (read-only). Nothing here trades or changes the scanner.

The snapshot-002 study (`research/cradar_snapshot_002/`) tested the scanner's binary alerts (first firing per
episode). This study tests the **continuous** scores instead: the V1.1 `pre_score` that the scanner stores for every
coin on every scan (`candidate_evaluations`), and the AI `surge_score` (`assessments`).

Plan, frozen before any run: `docs/prereg/scanner-scores-plan.json` (SHA-256 in `scanner-scores-plan.sha256`;
the runner refuses to start if the hash differs). Train before 16 Nov 2026, 24 h embargo, test after.

## Run (owner PC)

```powershell
C:\cradar-snap002\venv\Scripts\python.exe -I research\scanner_scores\score_study.py C:/cradar-snap002/snap002.db C:/cradar-snap002/work/scanner_scores.json
python -m unittest tests.test_scanner_scores -v   # synthetic only
```

Run from the repository root (the default plan path is relative to the repo).
