"""The Azure adapters of a live run of the conformance set (docs/specs/15-azure-adapters.md).

Imported only when `AIA_LIVE_AZURE` is `1`. The Azure settings come from the environment. A test
gets its own blob prefix and its own index with its synonym map, and `remove` takes them away
when it ends.
"""

import uuid
from contextlib import suppress
from pathlib import Path
from typing import get_args

from azure.core.exceptions import ResourceNotFoundError

from app.adapters._azure import close_credential
from app.adapters.azure_files import AzureBlobFileStore
from app.adapters.azure_models import AzureModels
from app.adapters.azure_parser import ContentUnderstandingParser
from app.adapters.azure_search import AzureSearch
from app.settings import settings
from contracts.ports import Area


def file_store(folder: Path) -> AzureBlobFileStore:
    return AzureBlobFileStore(settings.azure_blob_url, f"test/{uuid.uuid4().hex}/")


def parser(folder: Path) -> ContentUnderstandingParser:
    return ContentUnderstandingParser(settings.azure_parser_url or settings.azure_ai_url)


def search(folder: Path) -> AzureSearch:
    return AzureSearch(settings.azure_search_url, f"test-{uuid.uuid4().hex}")


def models(folder: Path) -> AzureModels:
    return AzureModels(settings.azure_ai_url, settings.azure_deployments)


async def remove(adapter: object) -> None:
    """Take away what a test made on the service, and close the clients of the adapter.

    A test runs on its own event loop, so the clients and the sign-in of one test serve no other.
    """
    if isinstance(adapter, AzureBlobFileStore):
        # Never the files of the store: only what stands under the folder of a test.
        assert adapter._prefix.startswith("test/"), adapter._prefix
        for area in get_args(Area):
            container = adapter._service.get_container_client(area)
            async for blob in container.list_blobs(name_starts_with=adapter._prefix):
                await container.delete_blob(blob.name)
    if isinstance(adapter, AzureSearch):
        assert adapter._name.startswith("test-"), adapter._name
        # The service holds few synonym maps: a test that failed early must leave none.
        with suppress(ResourceNotFoundError):
            await adapter._indexes.delete_index(adapter._name)
        with suppress(ResourceNotFoundError):
            await adapter._indexes.delete_synonym_map(adapter._synonyms)
    aclose = getattr(adapter, "aclose", None)
    if aclose is not None:
        await aclose()
    await close_credential()
