from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.fleet.importing import CsvImportError, decode_csv


class CsvImportCommand(BaseCommand):
    importer = None  # set by each command

    def add_arguments(self, parser):
        parser.add_argument("csv_file", type=Path)
        parser.add_argument(
            "--dry-run", action="store_true", help="Check the file and report; save nothing."
        )

    def handle(self, *args, csv_file, dry_run, **options):
        if not csv_file.is_file():
            raise CommandError(f"No such file: {csv_file}")
        try:
            report = type(self).importer(decode_csv(csv_file.read_bytes()), dry_run=dry_run)
        except CsvImportError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(report.render())
