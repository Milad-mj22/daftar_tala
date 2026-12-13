from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections


class Command(BaseCommand):
    help = "Create a consistent SQLite snapshot with the SQLite backup API."

    def add_arguments(self, parser):
        parser.add_argument("--output", type=Path)

    def handle(self, *args, **options):
        database = connections["default"]
        if database.vendor != "sqlite":
            raise CommandError("This command requires SQLite.")
        output = options["output"] or settings.BASE_DIR / "backups" / f"zarrin-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite3"
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            output.touch(exist_ok=False)
        except FileExistsError as error:
            raise CommandError(f"Destination already exists: {output}") from error
        try:
            database.ensure_connection()
            with closing(sqlite3.connect(output)) as target:
                database.connection.backup(target)
                if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise CommandError("Backup integrity check failed.")
        except Exception:
            output.unlink(missing_ok=True)
            raise
        self.stdout.write(self.style.SUCCESS(str(output.resolve())))

