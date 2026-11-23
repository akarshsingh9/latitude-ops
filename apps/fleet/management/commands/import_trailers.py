from apps.fleet import importing

from ._base import CsvImportCommand


class Command(CsvImportCommand):
    help = "Import trailers from a CSV file (headers are listed in apps/fleet/importing.py)."
    importer = staticmethod(importing.import_trailers)
