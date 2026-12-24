"""Download the latest BNF coding system release from the NHSBSA Open Data Portal (ODP) API.

This module handles downloading the latest release CSV from the ODP API, and deriving the metadata required to import it into OpenCodelists.

It is used by the following Django management commands:
- `fetch_bnf_data`, to download the latest release CSV without importing it
-  `import_latest_data` to download and then import the latest release CSV

The `import_data.py` module handles importing the associated metadata
into the core database and loading the release data into a newly-created
coding system release database.

In this module, `release_dir` is the directory containing existing BNF release CSVs and the destination for newly-downloaded CSVs.

The Downloader:

1. finds the latest BNF release CSV stored locally;
2. fetches the current year's release metadata from the NHSBSA ODP API;
3. compares the latest local and ODP releases; and
4. downloads the latest CSV when the local data is missing or out of date.

When used by `import_latest_data`, the Downloader also checks whether the latest release has already been imported for the corresponding existing local CSV.
This allows a previously-downloaded CSV to be reused if it hasn't been imported, or raise if it has so that we don't re-import it.

A missing CSV for an already-imported release is unexpected and
warrants further investigation, so a `BNFReleaseFileMissingError` is raised.

When used by `fetch_bnf_data`, this import-state check is disabled.

The Downloader only fetches the latest available release; it does not
download any intervening releases.

To download the latest release CSV, run:

`dokku run opencodelists python manage.py fetch_bnf_data /coding_system_data_block_storage/data/bnf/`

To download and import the latest release CSV, run:

`dokku run opencodelists python manage.py import_latest_data /coding_system_data_block_storage/data/bnf/`

BNF release information is available from the NHSBSA ODP:

- Current Year dataset:
  https://opendata.nhsbsa.net/dataset/bnf-code-information-current-year
- Historic dataset:
  https://opendata.nhsbsa.net/dataset/bnf-code-information-historic

The Current Year dataset has previously retained releases from earlier
calendar years. The Historic dataset contains archived BNF releases.

"""

import logging
import re
from datetime import datetime
from pathlib import Path

import requests
from requests.exceptions import RequestException

from coding_systems.versioning.models import CodingSystemRelease, ReleaseState


log = logging.getLogger(__name__)


class BNFReleaseNameError(Exception):
    """Raised when a BNF release name has an unexpected format."""


class BNFReleaseFileMissingError(Exception):
    """Raised when a BNF release has already been imported, but its CSV file is missing."""


class Downloader:
    def __init__(self, release_dir):
        self.release_dir = Path(release_dir)

    def download_latest_release(self, check_imported=True):
        """Return the latest BNF CSV path and its import metadata.

        Download the CSV if it is not already available locally.

        If `check_imported=True` and the latest release has already been imported:
        - Raise `ValueError` if its CSV exists locally, as expected by
        `import_latest_data`.
        - Raise `BNFReleaseFileMissingError` if its CSV is missing,
        as this is unexpected and warrants investigation.

        If `check_imported=False`, fetch the latest release CSV without checking if it's been imported.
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

        # Check whether we have the latest release CSV file locally.
        csv_exists = csv_path is not None and parse_name(csv_path.name) == (
            download_metadata["date"],
            download_metadata["version"],
        )

        # For `import_latest_data` management command, raise an error
        # if we don't have the latest CSV locally but have already
        # imported the latest release, or raise the expected ValueError
        # if we've got a CSV and have imported the latest release.
        if (
            check_imported
            and CodingSystemRelease.objects.filter(
                coding_system="bnf",
                release_name=import_metadata["release_name"],
                valid_from=import_metadata["valid_from"],
                state=ReleaseState.READY,
            ).exists()
        ):
            if not csv_exists:
                raise BNFReleaseFileMissingError(
                    f"BNF release {import_metadata['release_name']} has already been imported, but its CSV is missing from {self.release_dir}"
                )
            raise ValueError("Latest release already imported")

        if csv_exists:
            log.info(
                "Latest BNF release CSV file already exists locally: %s",
                csv_path,
            )
            return csv_path, import_metadata

        log.info("New BNF release available: %s.", download_metadata["name"])
        release_csv_path = self._download_csv(
            download_metadata["date"],
            download_metadata["version"],
            download_metadata["url"],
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

    def _download_csv(self, date, version, url):
        """
        Download the latest BNF coding system release CSV from the NHSBSA ODP API.

        Returns the Path of the downloaded CSV file.
        """
        filename = f"bnf_code_current_{date}_version_{version}.csv"
        download_path = self.release_dir / filename

        try:
            log.info("Downloading the latest BNF release CSV...")
            with requests.get(
                url,
                timeout=10,
            ) as response:
                response.raise_for_status()

                with download_path.open("wb") as f:
                    f.write(response.content)
        except RequestException as e:
            e.add_note("Failed to download the latest BNF release CSV from ODP")
            raise

        log.info("Downloaded BNF release to: %s", download_path)
        return download_path


def parse_name(name):
    """Given a BNF release name or filename, extract the release date and version.

    Supports:
    - Legacy CSV filenames, e.g. `bnf_code_202412_version_86.csv`.
    - Current CSV filenames, e.g. `bnf_code_current_202608_version_90.csv`.
    - ODP release names, e.g. `BNF_CODE_CURRENT_202608_VERSION_90`.
    - ODP release names with a `_FINAL` suffix, as used in August 2025.

    Returns a tuple of `(date, version)`, where date is a `str` in YYYYMM
    format and version is an `int`.

    For example:
        >>> date, version = parse_name("bnf_code_current_202608_version_90.csv")
        >>> date
        '202608'
        >>> version
        90
    """

    match = re.match(
        r"^BNF_CODE_(?:CURRENT_)?(\d{6})_VERSION_(\d+)(?:_FINAL)?(?:\.csv)?$",
        name,
        re.IGNORECASE,
    )

    if match is None:
        raise BNFReleaseNameError(f"Unexpected BNF release name: {name}")

    date = match.group(1)
    version = int(match.group(2))

    return date, version


def get_release_metadata():
    """
    Get metadata for all BNF coding system releases published in the NHSBSA ODP Current Year dataset.

    Returns a dict containing deserialized ODP API response data.
    """
    url = "https://opendata.nhsbsa.net/api/3/action/package_show?id=bnf-code-information-current-year"
    try:
        log.debug("Fetching ODP metadata for the current year's BNF releases...")
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        return response.json()
    except RequestException as e:
        e.add_note("Failed to fetch the current year's BNF release metadata from ODP")
        raise
