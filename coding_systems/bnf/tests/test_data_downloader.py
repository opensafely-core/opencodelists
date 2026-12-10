from datetime import date

import pytest
import responses

from coding_systems.bnf.data_downloader import Downloader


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
def mocked_odp_response_data():
    """Fixture that returns a dict of data representing a deserialized ODP API response. Contains July, August and September 2026 release metadata."""
    return {
        "result": {
            "resources": [
                {
                    "name": SEPTEMBER_RELEASE_INFO["name"],
                    "url": SEPTEMBER_RELEASE_INFO["url"],
                },
                {
                    "name": "BNF_CODE_CURRENT_202608_VERSION_90",
                    "url": "https://example.com/download/bnf_code_current_202608_version_90.csv",
                },
                {
                    "name": "BNF_CODE_CURRENT_202607_VERSION_90",
                    "url": "https://example.com/download/bnf_code_current_202607_version_90.csv",
                },
            ]
        }
    }


@responses.activate
def test_download_latest_release_success(mocked_odp_response_data, mock_bnf_data_dir):
    """Download the latest BNF CSV and return its path and import metadata."""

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
    """Reuse the latest local coding system release CSV without downloading it again."""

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


@responses.activate
def test_get_download_and_import_metadata(mocked_odp_response_data, mock_bnf_data_dir):
    """Return download and import metadata for the latest ODP release."""

    responses.get(
        ODP_URL,
        json=mocked_odp_response_data,
        status=200,
    )

    downloader = Downloader(mock_bnf_data_dir)

    download_metadata, import_metadata = downloader._get_download_and_import_metadata()

    assert download_metadata == {
        "date": "202609",
        "version": 90,
        "name": "BNF_CODE_CURRENT_202609_VERSION_90",
        "url": "https://example.com/download/bnf_code_current_202609_version_90.csv",
    }

    assert import_metadata == {
        "release": "90 (2026-09-01)",
        "release_name": "90 (2026-09-01)",
        "valid_from": date(2026, 9, 1),
        "import_ref": "bnf_code_current_202609_version_90.csv",
    }


@responses.activate
def test_get_latest_release_metadata(mocked_odp_response_data, mock_bnf_data_dir):
    """Return only the metadata required by the shared import_latest_data management command."""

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
