from datetime import date
from unittest.mock import patch

import pytest
from django.core.management import call_command
from requests.exceptions import HTTPError, Timeout

from coding_systems.bnf.data_downloader import (
    BNFReleaseFileMissingError,
    BNFReleaseNameError,
)
from coding_systems.versioning.models import CodingSystemRelease, ReleaseState


@pytest.fixture
def mock_bnf_data_dir(tmp_path):
    """Fixture to create a temporary directory with a 'bnf' subdirectory containing mock BNF coding release system CSVs:

    tmp_path/
        └ bnf/
            └ bnf_code_current_202608_version_90.csv
            └ bnf_code_current_202607_version_90.csv

    """
    csv_dir = tmp_path / "bnf"
    csv_dir.mkdir()

    csv_files = [
        "bnf_code_current_202608_version_90.csv",
        "bnf_code_current_202607_version_90.csv",
    ]

    for file in csv_files:
        (csv_dir / file).touch()

    return csv_dir


@pytest.fixture
def mock_empty_bnf_data_dir(tmp_path):
    """Fixture to create a temporary directory with an empty 'bnf' subdirectory:

    tmp_path/
        └ bnf/

    """
    csv_dir = tmp_path / "bnf"
    csv_dir.mkdir()

    return csv_dir


@patch("coding_systems.bnf.import_data.import_release", autospec=True)
@patch("coding_systems.bnf.data_downloader.Downloader.download_latest_release")
def test_import_latest_data_passes_release_csv_to_importer(
    mock_download_latest_release, mock_import_release, mock_bnf_data_dir
):
    """Pass the coding system release CSV path and metadata from the BNF data downloader to the BNF data importer."""

    release_csv_path = mock_bnf_data_dir / "bnf_code_current_202608_version_90.csv"

    metadata = {
        "release": "90 (2026-08-01)",
        "release_name": "90 (2026-08-01)",
        "valid_from": date(2026, 8, 1),
        "import_ref": "bnf_code_current_202608_version_90.csv",
    }

    mock_download_latest_release.return_value = (
        release_csv_path,
        metadata,
    )

    call_command(
        "import_latest_data",
        "bnf",
        mock_bnf_data_dir,
    )

    mock_download_latest_release.assert_called_once()

    mock_import_release.assert_called_once_with(release_csv_path, **metadata)


@pytest.mark.django_db
@patch("coding_systems.bnf.import_data.import_release", autospec=True)
@patch(
    "coding_systems.bnf.data_downloader.Downloader._get_download_and_import_metadata"
)
def test_import_latest_data_latest_coding_system_release_already_exists(
    mock_get_download_and_import_metadata,
    mock_import_release,
    mock_bnf_data_dir,
    capsys,
):
    """Exit without importing when the latest BNF release already exists."""

    download_metadata = {
        "date": "202608",
        "version": 90,
        "name": "BNF_CODE_CURRENT_202608_VERSION_90",
        "url": "https://example.com/download/bnf_code_current_202608_version_90.csv",
    }

    import_metadata = {
        "release": "90 (2026-08-01)",
        "release_name": "90 (2026-08-01)",
        "valid_from": date(2026, 8, 1),
        "import_ref": "bnf_code_current_202608_version_90.csv",
    }

    mock_get_download_and_import_metadata.return_value = (
        download_metadata,
        import_metadata,
    )

    CodingSystemRelease.objects.create(
        coding_system="bnf",
        release_name="90 (2026-08-01)",
        valid_from=date(2026, 8, 1),
        state=ReleaseState.READY,
    )

    with pytest.raises(SystemExit) as error:
        call_command(
            "import_latest_data",
            "bnf",
            mock_bnf_data_dir,
        )

    assert error.value.code == 1
    mock_import_release.assert_not_called()

    captured = capsys.readouterr()
    assert (
        "A coding_systems.bnf coding system release already exists for the latest release (90 (2026-08-01)) "
        "and valid from date (2026-08-01)." in captured.out
    )


@pytest.mark.django_db
@patch("coding_systems.bnf.import_data.import_release", autospec=True)
@patch(
    "coding_systems.bnf.data_downloader.Downloader._get_download_and_import_metadata"
)
@patch("coding_systems.bnf.data_downloader.Downloader._download_csv")
def test_import_latest_data_no_csv_latest_coding_system_release_already_exists(
    mock_download_csv,
    mock_get_download_and_import_metadata,
    mock_import_release,
    mock_empty_bnf_data_dir,
):
    """Propagate an error when an imported BNF release has no corresponding local CSV file."""

    download_metadata = {
        "date": "202608",
        "version": 90,
        "name": "BNF_CODE_CURRENT_202608_VERSION_90",
        "url": "https://example.com/download/bnf_code_current_202608_version_90.csv",
    }

    import_metadata = {
        "release": "90 (2026-08-01)",
        "release_name": "90 (2026-08-01)",
        "valid_from": date(2026, 8, 1),
        "import_ref": "bnf_code_current_202608_version_90.csv",
    }

    mock_get_download_and_import_metadata.return_value = (
        download_metadata,
        import_metadata,
    )

    CodingSystemRelease.objects.create(
        coding_system="bnf",
        release_name="90 (2026-08-01)",
        valid_from=date(2026, 8, 1),
        state=ReleaseState.READY,
    )

    with pytest.raises(
        BNFReleaseFileMissingError,
        match="has already been imported, but its CSV is missing",
    ):
        call_command(
            "import_latest_data",
            "bnf",
            mock_empty_bnf_data_dir,
        )

    mock_download_csv.assert_not_called()
    mock_import_release.assert_not_called()


def test_import_latest_data_latest_coding_system_non_directory_arg(
    mock_bnf_data_dir,
):
    """Raise FileNotFoundError when the release_dir passed to the data_downloader is invalid."""

    non_dir_path = mock_bnf_data_dir / "test.csv"

    with pytest.raises(FileNotFoundError) as error:
        call_command(
            "import_latest_data",
            "bnf",
            non_dir_path,
        )

    assert str(error.value) == (
        f"BNF CSV directory does not exist or is not a directory: {non_dir_path}"
    )


@patch("coding_systems.bnf.import_data.import_release", autospec=True)
def test_import_latest_data_invalid_release_name(
    mock_import_release,
    mock_bnf_data_dir,
):
    """Raise BNFReleaseNameError when the BNF release name or filename does not match the format we expect and do not mistake the exception for an already-imported release."""
    (mock_bnf_data_dir / "unexpected_name.csv").touch()

    with pytest.raises(
        BNFReleaseNameError,
        match="Unexpected BNF release name: unexpected_name.csv",
    ):
        call_command(
            "import_latest_data",
            "bnf",
            mock_bnf_data_dir,
        )

    mock_import_release.assert_not_called()


@pytest.mark.parametrize(
    "exception_type, error_message",
    [
        pytest.param(HTTPError, "500 Server Error", id="http_error"),
        pytest.param(Timeout, "Request timed out", id="timeout"),
    ],
)
@patch("coding_systems.bnf.import_data.import_release", autospec=True)
@patch("coding_systems.bnf.data_downloader.Downloader.download_latest_release")
def test_import_latest_data_download_failure(
    mock_download_latest_release,
    mock_import_release,
    mock_bnf_data_dir,
    exception_type,
    error_message,
):
    """Propagate downloader HTTP and timeout errors without calling `import_release`."""

    mock_download_latest_release.side_effect = exception_type(error_message)

    with pytest.raises(exception_type, match=error_message):
        call_command(
            "import_latest_data",
            "bnf",
            mock_bnf_data_dir,
        )

    mock_import_release.assert_not_called()
