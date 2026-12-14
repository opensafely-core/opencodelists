from django.core.management import BaseCommand

from coding_systems.bnf.data_downloader import Downloader


class Command(BaseCommand):
    help = "Fetch the latest BNF coding system release CSV from the NHSBSA ODP API."

    def add_arguments(self, parser):
        parser.add_argument(
            "csv_directory",
            help="Path to the BNF data storage directory",
        )

    def handle(self, csv_directory, **kwargs):
        downloader = Downloader(csv_directory)
        downloader.download_latest_release(check_imported=False)
