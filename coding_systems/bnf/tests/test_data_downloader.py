from datetime import date

import pytest
import responses
from requests.exceptions import HTTPError, Timeout

from coding_systems.bnf.data_downloader import (
    BNFReleaseFileMissingError,
    BNFReleaseNameError,
    Downloader,
    get_release_metadata,
    parse_name,
)
from coding_systems.versioning.models import CodingSystemRelease, ReleaseState


SEPTEMBER_RELEASE_INFO = {
    "date": "202609",
    "name": "BNF_CODE_CURRENT_202609_VERSION_90",
    "url": "https://example.com/download/bnf_code_current_202609_version_90.csv",
    "version": 90,
}

CSV_FILE = """\
BNF_CHAPTER,BNF_CHAPTER_CODE
"Gastro-Intestinal System",01
"Cardiovascular System",02
"""

ODP_URL = "https://opendata.nhsbsa.net/api/3/action/package_show?id=bnf-code-information-current-year"


@pytest.fixture
def mock_bnf_data_dir(tmp_path):
    """Fixture to create a temporary BNF directory containing existing release CSVs for July and August 2026 releases.

    tmp_path/
        └── bnf/
            ├── bnf_code_current_202608_version_90.csv
            └── bnf_code_current_202607_version_90.csv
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
def mocked_odp_response_data():
    """Fixture that returns a dict of data representing a deserialized ODP API response. Contains July, August and September 2026 release metadata in non-chronological order."""
    return {
        "result": {
            "resources": [
                {
                    "name": "BNF_CODE_CURRENT_202608_VERSION_90",
                    "url": "https://example.com/download/bnf_code_current_202608_version_90.csv",
                },
                {
                    "name": SEPTEMBER_RELEASE_INFO["name"],
                    "url": SEPTEMBER_RELEASE_INFO["url"],
                },
                {
                    "name": "BNF_CODE_CURRENT_202607_VERSION_90",
                    "url": "https://example.com/download/bnf_code_current_202607_version_90.csv",
                },
            ]
        }
    }


@pytest.mark.django_db
@pytest.mark.parametrize(
    "existing_csvs",
    [
        pytest.param(
            [],
            id="empty_directory",
        ),
        pytest.param(
            [
                "bnf_code_current_202608_version_90.csv",
                "bnf_code_current_202607_version_90.csv",
            ],
            id="older_release_date",
        ),
        pytest.param(
            ["bnf_code_current_202609_version_88.csv"],
            id="older_release_version",
        ),
    ],
)
@responses.activate
def test_download_latest_release_success(
    mocked_odp_response_data,
    tmp_path,
    existing_csvs,
):
    """Download the latest BNF CSV when it is not available locally."""

    for filename in existing_csvs:
        (tmp_path / filename).touch()

    responses.get(
        ODP_URL,
        json=mocked_odp_response_data,
        status=200,
    )

    responses.get(
        SEPTEMBER_RELEASE_INFO["url"],
        body=CSV_FILE.encode("utf-8"),
        status=200,
    )

    downloader = Downloader(tmp_path)
    release_csv_path, metadata = downloader.download_latest_release()

    assert release_csv_path == (tmp_path / "bnf_code_current_202609_version_90.csv")
    assert metadata == {
        "release": "90 (2026-09-01)",
        "release_name": "90 (2026-09-01)",
        "valid_from": date(2026, 9, 1),
        "import_ref": "bnf_code_current_202609_version_90.csv",
    }
    assert len(responses.calls) == 2
    assert release_csv_path.read_text() == CSV_FILE


@pytest.mark.parametrize(
    "path, is_file",
    [
        pytest.param("not_a_dir.csv", True, id="csv_file"),
        pytest.param("non_existent_dir", False, id="non_existent_dir"),
    ],
)
def test_download_latest_release_invalid_release_dir(tmp_path, path, is_file):
    """Raise FileNotFoundError when the release directory is invalid."""
    csv_directory = tmp_path / path

    if is_file:
        csv_directory.touch()

    with pytest.raises(FileNotFoundError) as exc_info:
        downloader = Downloader(csv_directory)
        downloader.download_latest_release()

    assert str(exc_info.value) == (
        f"BNF CSV directory does not exist or is not a directory: {csv_directory}"
    )


@pytest.mark.django_db
@responses.activate
def test_download_latest_release_handles_csv_already_exists(
    mocked_odp_response_data,
    mock_bnf_data_dir,
):
    """Reuse the existing latest local CSV when the corresponding release has not been imported yet."""

    responses.get(
        ODP_URL,
        json=mocked_odp_response_data,
        status=200,
    )

    (mock_bnf_data_dir / "bnf_code_current_202609_version_90.csv").touch()

    downloader = Downloader(mock_bnf_data_dir)
    release_csv_path, metadata = downloader.download_latest_release()

    assert (
        release_csv_path == mock_bnf_data_dir / "bnf_code_current_202609_version_90.csv"
    )
    assert metadata == {
        "release": "90 (2026-09-01)",
        "release_name": "90 (2026-09-01)",
        "valid_from": date(2026, 9, 1),
        "import_ref": "bnf_code_current_202609_version_90.csv",
    }

    assert len(responses.calls) == 1


@pytest.mark.django_db
@responses.activate
def test_download_latest_release_handles_csv_and_release_record_already_exist(
    mocked_odp_response_data,
    mock_bnf_data_dir,
):
    """Raise a ValueError when the latest local CSV exists and the corresponding release has already been imported."""

    responses.get(
        ODP_URL,
        json=mocked_odp_response_data,
        status=200,
    )

    (mock_bnf_data_dir / "bnf_code_current_202609_version_90.csv").touch()

    CodingSystemRelease.objects.create(
        coding_system="bnf",
        release_name="90 (2026-09-01)",
        valid_from=date(2026, 9, 1),
        state=ReleaseState.READY,
    )

    downloader = Downloader(mock_bnf_data_dir)

    with pytest.raises(ValueError, match="Latest release already imported"):
        downloader.download_latest_release()

    assert len(responses.calls) == 1


@pytest.mark.django_db
@responses.activate
def test_download_latest_release_handles_csv_missing_release_record_already_exists(
    mocked_odp_response_data,
    mock_bnf_data_dir,
):
    """Raise a BNFReleaseFileMissingError when the latest release has been imported, but the corresponding CSV file does not exist."""

    responses.get(
        ODP_URL,
        json=mocked_odp_response_data,
        status=200,
    )

    CodingSystemRelease.objects.create(
        coding_system="bnf",
        release_name="90 (2026-09-01)",
        valid_from=date(2026, 9, 1),
        state=ReleaseState.READY,
    )

    downloader = Downloader(mock_bnf_data_dir)

    with pytest.raises(
        BNFReleaseFileMissingError,
        match="has already been imported, but its CSV is missing",
    ):
        downloader.download_latest_release()

    assert len(responses.calls) == 1


@responses.activate
def test_download_latest_release_invalid_release_name(mock_bnf_data_dir):
    """Raise a BNFReleaseNameError error when passed an unexpected filename for the latest local release csv."""

    (mock_bnf_data_dir / "unexpected_name.csv").touch()

    downloader = Downloader(mock_bnf_data_dir)

    with pytest.raises(
        BNFReleaseNameError,
        match="Unexpected BNF release name: unexpected_name.csv",
    ):
        downloader.download_latest_release()

    assert len(responses.calls) == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    "exception, response_kwargs",
    [
        pytest.param(
            HTTPError,
            {"status": 500},
            id="http_error",
        ),
        pytest.param(
            Timeout,
            {"body": Timeout("Request timed out")},
            id="timeout",
        ),
    ],
)
@pytest.mark.parametrize(
    "failing_url, exception_str",
    [
        pytest.param(
            ODP_URL,
            "Failed to fetch the current year's BNF release metadata from ODP",
            id="metadata_request",
        ),
        pytest.param(
            SEPTEMBER_RELEASE_INFO["url"],
            "Failed to download the latest BNF release CSV from ODP",
            id="csv_download_request",
        ),
    ],
)
@responses.activate
def test_download_latest_release_failure(
    mocked_odp_response_data,
    mock_bnf_data_dir,
    exception,
    response_kwargs,
    failing_url,
    exception_str,
):
    """Propagate HTTP and timeout errors when fetching metadata or downloading the CSV."""

    if failing_url == SEPTEMBER_RELEASE_INFO["url"]:
        responses.get(
            ODP_URL,
            json=mocked_odp_response_data,
            status=200,
        )

    responses.get(
        failing_url,
        **response_kwargs,
    )

    downloader = Downloader(mock_bnf_data_dir)

    with pytest.raises(exception) as exc_info:
        downloader.download_latest_release()

    assert exception_str in exc_info.value.__notes__

    assert not (mock_bnf_data_dir / "bnf_code_current_202609_version_90.csv").exists()


@responses.activate
def test_get_latest_release_metadata(mocked_odp_response_data, mock_bnf_data_dir):
    """Return the metadata required by the shared `import_latest_data` management command to import a release."""

    responses.get(
        ODP_URL,
        json=mocked_odp_response_data,
        status=200,
    )

    downloader = Downloader(mock_bnf_data_dir)
    import_metadata = downloader.get_latest_release_metadata()

    assert import_metadata == {
        "release": "90 (2026-09-01)",
        "release_name": "90 (2026-09-01)",
        "valid_from": date(2026, 9, 1),
        "import_ref": "bnf_code_current_202609_version_90.csv",
    }


@pytest.mark.parametrize(
    "exception, response_kwargs",
    [
        pytest.param(
            HTTPError,
            {"status": 500},
            id="http_error",
        ),
        pytest.param(
            Timeout,
            {"body": Timeout("Request timed out")},
            id="timeout",
        ),
    ],
)
@responses.activate
def test_get_latest_release_metadata_failure(
    mock_bnf_data_dir, exception, response_kwargs
):
    """Propagate HTTP and timeout errors when fetching metadata for the latest BNF release."""

    responses.get(
        ODP_URL,
        **response_kwargs,
    )

    downloader = Downloader(mock_bnf_data_dir)

    with pytest.raises(exception) as exc_info:
        downloader.get_latest_release_metadata()

    assert (
        "Failed to fetch the current year's BNF release metadata from ODP"
        in exc_info.value.__notes__
    )


@pytest.mark.django_db
@responses.activate
def test_download_csv_success(mock_bnf_data_dir):
    """Download the latest release CSV and return it's Path."""
    responses.get(
        SEPTEMBER_RELEASE_INFO["url"],
        body=CSV_FILE.encode("utf-8"),
        status=200,
    )

    downloader = Downloader(mock_bnf_data_dir)
    download_path = downloader._download_csv(
        SEPTEMBER_RELEASE_INFO["date"],
        SEPTEMBER_RELEASE_INFO["version"],
        SEPTEMBER_RELEASE_INFO["url"],
    )

    assert download_path == (
        mock_bnf_data_dir / "bnf_code_current_202609_version_90.csv"
    )
    assert len(responses.calls) == 1
    assert download_path.read_text() == CSV_FILE


@pytest.mark.django_db
@pytest.mark.parametrize(
    "exception, response_kwargs",
    [
        pytest.param(
            HTTPError,
            {"status": 500},
            id="http_error",
        ),
        pytest.param(
            Timeout,
            {"body": Timeout("Request timed out")},
            id="timeout",
        ),
    ],
)
@responses.activate
def test_download_csv_failure(mock_bnf_data_dir, exception, response_kwargs):
    """Raise HTTP and timeout errors when downloading a release CSV."""
    responses.get(
        SEPTEMBER_RELEASE_INFO["url"],
        **response_kwargs,
    )

    downloader = Downloader(mock_bnf_data_dir)

    with pytest.raises(exception) as exc_info:
        downloader._download_csv(
            SEPTEMBER_RELEASE_INFO["date"],
            SEPTEMBER_RELEASE_INFO["version"],
            SEPTEMBER_RELEASE_INFO["url"],
        )

    assert (
        "Failed to download the latest BNF release CSV from ODP"
        in exc_info.value.__notes__
    )


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(
            "BNF_CODE_CURRENT_202608_VERSION_90",
            id="name_upper",
        ),
        pytest.param(
            "bnf_code_current_202608_version_90",
            id="name_lower",
        ),
        pytest.param(
            "BNF_CODE_CURRENT_202608_VERSION_90_FINAL",
            id="name_upper_final",
        ),
        pytest.param(
            "bnf_code_current_202608_version_90.csv",
            id="filename_lower",
        ),
        pytest.param(
            "BNF_CODE_CURRENT_202608_VERSION_90.csv",
            id="filename_upper",
        ),
        pytest.param(
            "bnf_code_current_202608_version_90_final.csv",
            id="filename_lower_final",
        ),
        pytest.param(
            "bnf_code_202608_version_90.csv",
            id="filename_legacy",
        ),
    ],
)
def test_parse_name(name):
    """Extract the release date and version from supported BNF names."""
    date, version = parse_name(name)
    assert date == "202608"
    assert version == 90


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("not_a_bnf_file.csv", id="invalid_name"),
        pytest.param(
            "bnf_code_current_202608.csv",
            id="missing_version",
        ),
    ],
)
def test_parse_name_invalid(name):
    """Raise BNFReleaseNameError for unsupported BNF release names."""
    with pytest.raises(BNFReleaseNameError) as exc_info:
        parse_name(name)

    assert str(exc_info.value) == (f"Unexpected BNF release name: {name}")


@responses.activate
def test_get_release_metadata_success(mocked_odp_response_data):
    """Return import metadata for the latest BNF release."""

    responses.get(
        ODP_URL,
        json=mocked_odp_response_data,
        status=200,
    )

    metadata = get_release_metadata()

    assert metadata == mocked_odp_response_data
    assert len(responses.calls) == 1


@pytest.mark.parametrize(
    "exception, response_kwargs",
    [
        pytest.param(
            HTTPError,
            {"status": 500},
            id="http_error",
        ),
        pytest.param(
            Timeout,
            {"body": Timeout("Request timed out")},
            id="timeout",
        ),
    ],
)
@responses.activate
def test_get_release_metadata_failure(
    exception,
    response_kwargs,
):
    """Raise HTTP and timeout errors when fetching ODP metadata."""

    responses.get(
        ODP_URL,
        **response_kwargs,
    )

    with pytest.raises(exception) as exc_info:
        get_release_metadata()

    assert (
        "Failed to fetch the current year's BNF release metadata from ODP"
        in exc_info.value.__notes__
    )
