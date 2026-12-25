# Composer Drive path translator

This is an unconnected deployment helper. It stages explicitly mapped Drive
folders into a fresh temporary bank before starting the existing Composer
process. Original Drive files are read only. Filenames and nested paths are
preserved. It does not generate audio or change the Composer Master.

## Requirements

Python 3, google-auth and requests. Configure Google Application Default
Credentials for an identity with read access to the selected folders only.
On Render, use a managed secret file for credentials where applicable, and set
GOOGLE_APPLICATION_CREDENTIALS to its path. Never commit credentials.

Set AI_COMP_DRIVE_RESOURCE_MAP to a JSON object mapping each existing
resource_id to its actual Drive folder ID. Each selected folder must contain
the relative paths expected by preferred_mapping and SFZ includes/samples.
ZIP files are not unpacked by this helper.

Start the existing Composer command through the wrapper, for example
    python /path/to/launch.py python /path/to/render_server.py

The wrapper sets AI_COMP_RESOURCE_BANK for the child process. Confirm the
correct service, folder IDs, available disk and read permissions before
deployment. Staging downloads the entire mapped folders on every start; large
banks may require a different cache strategy. Files are temporary and remain
until the instance is removed. An unsuccessful stage prevents startup.
Google Workspace documents and Drive shortcuts are deliberately unsupported.

## Validation

Run python -m unittest -v in this directory. Tests use a fake Drive reader.
Live authentication, download, SFZ validation and rendering remain untested.
