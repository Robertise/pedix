@echo off
REM Pedix ingestion helper. Sources come from sources.yaml (license gate applies).
REM Legacy sources are already in Qdrant: do NOT re-ingest them.
echo Registered sources and gate status:
python run_ingestion.py --list-sources
echo.
REM Add one line per NEW source once it is declared in sources.yaml, for example:
REM python run_ingestion.py --source-id cdc-hand-foot-mouth-2024
pause
