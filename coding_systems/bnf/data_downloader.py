import logging
from datetime import datetime
from pathlib import Path

from coding_systems.bnf.fetch_data import (
    download_csv,
    get_release_metadata,
    parse_name,
)
from coding_systems.versioning.models import CodingSystemRelease, ReleaseState


log = logging.getLogger(__name__)


class Downloader:
    def __init__(self, release_dir):
        self.release_dir = Path(release_dir)

    def download_latest_release(self):
        """Return the latest BNF CSV path and its import metadata.

        Download the CSV if it is not already available locally.
        If the latest CSV exists locally and its release has already
        been imported, raise ValueError as expected by `import_latest_data`.
        """
        if not self.release_dir.is_dir():
            raise FileNotFoundError(
                f"BNF CSV directory does not exist or is not a directory: {self.release_dir}"
            )

        # Find the latest local release file
        existing_files = self.release_dir.glob("*.csv")
        csv_path = max(
            existing_files,
            default=None,
            key=lambda file: parse_name(file.name),
        )

        download_metadata, import_metadata = self._get_download_and_import_metadata()

        # Check whether the latest local CSV we have matches the latest available ODP release.
        if csv_path is not None:
            csv_date, csv_version = parse_name(csv_path.name)

            if (
                csv_date == download_metadata["date"]
                and csv_version == download_metadata["version"]
            ):
                log.info(
                    "Latest BNF release CSV file already exists locally: %s",
                    csv_path,
                )
                # Check if we have already imported the latest coding system release.
                # If we have raise the error expected by `import_latest_data`
                if CodingSystemRelease.objects.filter(
                    coding_system="bnf",
                    release_name=import_metadata["release_name"],
                    valid_from=import_metadata["valid_from"],
                    state=ReleaseState.READY,
                ).exists():
                    raise ValueError("Latest release already imported")

                return csv_path, import_metadata

        log.info("New BNF release available: %s.", download_metadata["name"])
        release_csv_path = download_csv(
            download_metadata["date"],
            download_metadata["version"],
            download_metadata["url"],
            self.release_dir,
        )

        return release_csv_path, import_metadata

    def get_latest_release_metadata(self):
        """Return import metadata for the latest BNF release."""
        _, import_metadata = self._get_download_and_import_metadata()
        return import_metadata

    def _get_download_and_import_metadata(self):
        """Return download and import metadata for the latest BNF release.

        Retrieve the available releases from the ODP Current Year dataset and identify the latest using the date and version in the resource name.
        """
        odp_response = get_release_metadata()

        latest = max(
            odp_response["result"]["resources"],
            key=lambda resource: parse_name(resource["name"]),
        )

        date, version = parse_name(latest["name"])
        valid_from = datetime.strptime(date, "%Y%m").date()
        release_name = f"{version} ({valid_from})"
        filename = f"bnf_code_current_{date}_version_{version}.csv"

        download_metadata = {
            "date": date,
            "name": latest["name"],
            "version": version,
            "url": latest["url"],
        }

        import_metadata = {
            "release": release_name,
            "release_name": release_name,
            "valid_from": valid_from,
            "import_ref": filename,
        }

        return download_metadata, import_metadata
