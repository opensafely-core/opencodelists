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


class Downloader:
    def __init__(self, release_dir):
        self.release_dir = Path(release_dir)

    def download_latest_release(self, check_imported=True):
        """Return the latest BNF CSV path and its import metadata.

        Download the CSV if it is not already available locally.
        If the latest CSV exists locally and its release has already
        been imported, raise ValueError as expected by `import_latest_data`, when called with `check_imported=True`.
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
                # For `import_latest_data` management command, raise the expected error
                # if we've already imported the latest coding system release.
                if (
                    check_imported
                    and CodingSystemRelease.objects.filter(
                        coding_system="bnf",
                        release_name=import_metadata["release_name"],
                        valid_from=import_metadata["valid_from"],
                        state=ReleaseState.READY,
                    ).exists()
                ):
                    raise ValueError("Latest release already imported")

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
    Get metadata for all BNF coding system releases published in the
    current calendar year (Jan to Dec) from the NHSBSA ODP API.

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
