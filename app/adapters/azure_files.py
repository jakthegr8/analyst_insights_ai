"""The file store on Azure Blob Storage.

One container per area, with the name of the area. The containers exist before the application
starts. The name of a blob is the prefix of the store and then the path. Rules:
docs/specs/15-azure-adapters.md and docs/specs/02-interfaces-and-fakes.md.

shortcut: the storage account has a flat namespace. With a hierarchical namespace a folder is a
blob too: `stat` and `list` would return it. Leave the folders out when such an account is needed.
"""

from datetime import datetime
from typing import Any, Literal

from azure.core import MatchConditions
from azure.core.exceptions import (
    AzureError,
    ResourceExistsError,
    ResourceModifiedError,
    ResourceNotFoundError,
)
from azure.storage.blob import StorageErrorCode
from azure.storage.blob.aio import BlobClient, BlobServiceClient, LinearRetry

from app import clock
from app.adapters._azure import credential, unavailable
from app.adapters._paths import check_erasable, check_path, check_prefix
from contracts.ports import Area, FileChanged, FileExists, FileInfo, FileMissing

_SERVICE = "The file store"

# The library waits 60 seconds for a reply, as long as the policy snapshot may go without a check:
# one lost reply stopped every answer (seen on 2026-12-29). The 4 tries of a read that gets no
# reply end within that limit. An upload keeps the wait of the library: a large report on a slow
# connection needs it.
_READ_WAIT: dict[str, Any] = {"connection_timeout": 5, "read_timeout": 10}


def _info(area: Area, path: str, size: int, etag: str, modified: datetime) -> FileInfo:
    # A header gives the entity tag in quotes and a list gives it bare: one form for both.
    return FileInfo(
        area=area,
        path=path,
        size=size,
        etag=etag.strip('"'),
        modified_at=clock.to_text(modified),
    )


def _missing(error: AzureError) -> bool:
    """True when the error says only that the blob does not exist.

    A container that does not exist is a fault of the set-up, not a missing file.
    """
    return (
        isinstance(error, ResourceNotFoundError)
        and getattr(error, "error_code", None) != StorageErrorCode.CONTAINER_NOT_FOUND
    )


class AzureBlobFileStore:
    def __init__(self, blob_url: str, prefix: str = "", *, notes_url: str = "") -> None:
        check_prefix(prefix)
        if prefix and not prefix.endswith("/"):
            # `run-1` would also take the blobs of `run-10`.
            raise ValueError("The prefix of a store is a folder: it ends with /")
        self._prefix = prefix
        # The library waits 18 seconds and more between its tries, also when no sign-in
        # exists: too long for a question. Here: 3 more tries, about one second apart.
        def client(url: str) -> BlobServiceClient:
            retries = LinearRetry(backoff=1, random_jitter_range=1)
            return BlobServiceClient(url, credential=credential(), retry_policy=retries)

        self._service = client(blob_url)
        # An account of its own, with no versions and no soft delete: an erased note is gone.
        self._notes = client(notes_url) if notes_url else None

    def _account(self, area: Area) -> BlobServiceClient:
        if area != "notes":
            return self._service
        if self._notes is None:
            raise unavailable(_SERVICE, RuntimeError("no storage account for the area notes"))
        return self._notes

    def _blob(self, area: Area, path: str) -> BlobClient:
        return self._account(area).get_blob_client(area, self._prefix + path)

    async def get(self, area: Area, path: str) -> bytes:
        check_path(path)
        try:
            download = await self._blob(area, path).download_blob(**_READ_WAIT)
            content: bytes = await download.readall()
            return content
        except AzureError as error:
            if _missing(error):
                raise FileMissing(f"{area}/{path}") from None
            raise unavailable(_SERVICE, error) from None

    async def put(
        self,
        area: Area,
        path: str,
        data: bytes,
        *,
        overwrite: bool = False,
        if_match: str | None = None,
    ) -> FileInfo:
        check_path(path)
        condition: dict[str, Any] = {}
        if if_match is not None:
            # The service compares the tag in quotes. `_info` took them off.
            condition = {"etag": f'"{if_match}"', "match_condition": MatchConditions.IfNotModified}
        try:
            # With `overwrite=False` the library sends `If-None-Match: *`: the service refuses a
            # blob that exists, in one atomic step.
            # shortcut: when the reply to such a write is lost, the library sends it again and
            # meets its own blob: `FileExists` or `FileChanged` for a write that arrived.
            # Compare the content after a second try when a caller cannot take that.
            stored = await self._blob(area, path).upload_blob(
                data, overwrite=overwrite, **condition
            )
        except AzureError as error:
            if isinstance(error, ResourceExistsError) and not overwrite:
                raise FileExists(f"{area}/{path}") from None
            if isinstance(error, ResourceModifiedError) and if_match is not None:
                raise FileChanged(f"{area}/{path}") from None
            raise unavailable(_SERVICE, error) from None
        return _info(area, path, len(data), stored["etag"], stored["last_modified"])

    async def stat(self, area: Area, path: str) -> FileInfo | None:
        check_path(path)
        try:
            found = await self._blob(area, path).get_blob_properties(**_READ_WAIT)
        except AzureError as error:
            if _missing(error):
                return None
            raise unavailable(_SERVICE, error) from None
        return _info(area, path, found.size, found.etag, found.last_modified)

    async def list(self, area: Area, prefix: str = "") -> list[FileInfo]:
        check_prefix(prefix)
        blobs = self._account(area).get_container_client(area).list_blobs(
            name_starts_with=(self._prefix + prefix) or None, **_READ_WAIT
        )
        try:
            found = [
                _info(
                    area,
                    blob.name.removeprefix(self._prefix),
                    blob.size,
                    blob.etag,
                    blob.last_modified,
                )
                async for blob in blobs
            ]
        except AzureError as error:
            raise unavailable(_SERVICE, error) from None
        return sorted(found, key=lambda info: info.path)

    async def delete(self, area: Literal["notes"], path: str) -> None:
        check_erasable(area)
        check_path(path)
        try:
            await self._blob(area, path).delete_blob()
        except AzureError as error:
            if not _missing(error):
                raise unavailable(_SERVICE, error) from None

    async def aclose(self) -> None:
        await self._service.close()
        if self._notes:
            await self._notes.close()
