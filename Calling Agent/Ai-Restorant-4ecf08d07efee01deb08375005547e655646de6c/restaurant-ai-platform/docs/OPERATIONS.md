# Operations

## Health checks
- `GET http://localhost:8000/api/health` checks database connectivity.
- `GET http://localhost:11434/api/tags` checks local Ollama model availability.

## Backup and restore
Run `backup.bat` from the project root. Keep backup files private and off the web root. Test restores periodically. `restore.bat <path>` asks for the exact word `RESTORE` before overwriting database contents.

## Reset demo data
There is no destructive reset button in this starter. To reset the database for a fresh demo, stop services and intentionally remove the Docker volume only after backing up anything you need: `docker compose down -v`. Then run `setup.bat` again. This command deletes database data.
