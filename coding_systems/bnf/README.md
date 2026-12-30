# BNF

BNF codes are used to identify anything that is prescribed in England (and maybe elsewhere).

For more details, see [our most popular blog post](https://www.bennett.ox.ac.uk/blog/2017/04/prescribing-data-bnf-codes/).

We obtain the data from the NHSBSA Open Data Portal (ODP). New releases are published monthly. [The release page](https://opendata.nhsbsa.net/dataset/bnf-code-information-current-year) displays each release for the current calendar year in the Data and Resources section. The name of each release contains the date and version for that release, for example, "BNF Code Information - Current - June 2026 Version 90". Each monthly release is published as a CSV file whose name includes the year, month and release version. For example, `bnf_code_current_202606_version_90.csv` corresponds to the June 2026 release of version 90.

Download the latest BNF release CSV and copy it to the BNF data directory on the block storage volume. On the dokku3 host, this directory is `/mnt/volume_opencodelists_coding_system_data/opencodelists/data/bnf/`.

Dokku bind-mounts this directory into OpenCodelists application containers at `/coding_system_data_block_storage/data/bnf/`. The import command runs inside a container, so it must use this container path.


## Automated updates

The latest BNF data is imported automatically, via a cron job that runs the script at `deploy/bin/import_latest_release.sh bnf` each Thursday.

## Manual updates

### Downloading and importing the latest release

To download and import the latest BNF coding system release, run:
```sh
dokku run opencodelists python manage.py import_latest_data bnf /coding_system_data_block_storage/data/bnf/
```

For details of the implementation, see `coding_systems/bnf/data_downloader.py` and `coding_systems/bnf/import_data.py`.


### Downloading the latest release without importing it
To download the latest BNF release CSV, run:

```sh
dokku run opencodelists python manage.py fetch_bnf_data /coding_system_data_block_storage/data/bnf/
```

This command downloads the latest release CSV if it is not already available locally, regardless of whether the release has been imported into OpenCodelists.

### Importing a specific release
To import an existing BNF release CSV, run:

```sh
dokku run opencodelists python manage.py import_coding_system_data bnf \
  CSV_FILE \
  --release RELEASE_NAME \
  --valid-from VALID_FROM \
  --import-ref IMPORT_REF
```

- `CSV_FILE` is the path inside the OpenCodelists application container to the downloaded CSV file in `/coding_system_data_block_storage/data/bnf/`.
- `RELEASE_NAME` identifies the release in `VERSION (DATE)` format.
  - `VERSION` is the release version number
  - `DATE` is the release date in `YYYY-MM-DD` format.
  - As the ODP filenames include only the year and month, use the first day of the month (for example, `2026-06-01`).
- `VALID_FROM` is the release date in `YYYY-MM-DD` format, not the date the data are imported into OpenCodelists.
- `IMPORT_REF` is an optional reference for additional information. Include the CSV filename.

For the example file `bnf_code_current_202606_version_90.csv`, use:

```sh
dokku run opencodelists python manage.py import_coding_system_data bnf \
  /coding_system_data_block_storage/data/bnf/bnf_code_current_202606_version_90.csv \
  --release '90 (2026-06-01)' \
  --valid-from 2026-06-01 \
  --import-ref bnf_code_current_202606_version_90.csv
```

After importing, restart the OpenCodelists app:

```sh
dokku ps:restart opencodelists
```
