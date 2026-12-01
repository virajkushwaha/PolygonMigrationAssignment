from abc import ABC, abstractmethod
import logging
from django.conf import settings

logger = logging.getLogger(__name__)


class StorageProvider(ABC):
    """
    Abstract interface for cloud storage providers used to store problem
    test cases and custom checkers.
    """

    @property
    @abstractmethod
    def provider_name(self):
        """Canonical short key for the provider (e.g., 'gdrive', 'azure')."""

    @property
    @abstractmethod
    def display_name(self):
        """Human-readable name for UI messages (e.g., 'Google Drive', 'Azure')."""

    def is_authorized(self):
        """Return True if the provider is ready/authorized to execute operations."""
        return True

    @abstractmethod
    def upload_test_case(self, problem_id, test_number, input_data, output_data):
        """Upload input and output files for a single test case."""

    @abstractmethod
    def delete_problem_files(self, problem_id):
        """Delete all existing files for the specified problem before re-upload."""

    @abstractmethod
    def upload_custom_checker(self, problem_id, file_name, file_content, mimetype='text/plain'):
        """Upload a custom checker file (source or compiled binary) for the problem."""


class GoogleDriveStorageAdapter(StorageProvider):
    """Adapter exposing GoogleDriveManager through the common StorageProvider interface."""

    def __init__(self, credentials_file=None, root_folder_id=None, token_file=None, manager=None):
        self.credentials_file = (
            credentials_file
            if credentials_file is not None
            else (
                getattr(settings, 'GOOGLE_DRIVE_CREDENTIALS_FILE', None)
                or getattr(settings, 'GOOGLE_DRIVE_OAUTH_CLIENT_FILE', None)
            )
        )
        self.root_folder_id = (
            root_folder_id
            if root_folder_id is not None
            else getattr(settings, 'GOOGLE_DRIVE_FOLDER_ID', None)
        )
        self.token_file = token_file
        self._manager = manager

    @property
    def provider_name(self):
        return 'gdrive'

    @property
    def display_name(self):
        return 'Google Drive'

    def is_authorized(self):
        from .GoogleDriveStorage import is_authorized
        return is_authorized(token_file=self.token_file)

    def _get_manager(self):
        if self._manager is None:
            from .GoogleDriveStorage import GoogleDriveManager
            self._manager = GoogleDriveManager(
                token_file=self.token_file,
                client_secrets_file=self.credentials_file,
                root_folder_id=self.root_folder_id,
            )
        return self._manager

    def upload_test_case(self, problem_id, test_number, input_data, output_data):
        return self._get_manager().upload_test_case(problem_id, test_number, input_data, output_data)

    def delete_problem_files(self, problem_id):
        return self._get_manager().empty_problem_files(problem_id)

    def upload_custom_checker(self, problem_id, file_name, file_content, mimetype='text/plain'):
        return self._get_manager().upload_file(problem_id, file_name, file_content, mimetype=mimetype)


class AzureStorageAdapter(StorageProvider):
    """Adapter exposing AzureBlobManager through the common StorageProvider interface."""

    def __init__(
        self,
        account_url=None,
        tenant_id=None,
        client_id=None,
        username=None,
        password=None,
        container_name=None,
        manager=None,
    ):
        self.account_url = account_url if account_url is not None else getattr(settings, 'AZURE_STORAGE_ACCOUNT_URL', None)
        self.tenant_id = tenant_id if tenant_id is not None else getattr(settings, 'AZURE_TENANT_ID', None)
        self.client_id = client_id if client_id is not None else getattr(settings, 'AZURE_CLIENT_ID', None)
        self.username = username if username is not None else getattr(settings, 'AZURE_USERNAME', None)
        self.password = password if password is not None else getattr(settings, 'AZURE_PASSWORD', None)
        self.container_name = container_name if container_name is not None else getattr(settings, 'AZURE_CONTAINER_NAME', None)
        self._manager = manager

    @property
    def provider_name(self):
        return 'azure'

    @property
    def display_name(self):
        return 'Azure'

    def _get_manager(self):
        if self._manager is None:
            from .AzureTestcase import AzureBlobManager
            self._manager = AzureBlobManager(
                account_url=self.account_url,
                tenant_id=self.tenant_id,
                client_id=self.client_id,
                username=self.username,
                password=self.password,
            )
        return self._manager

    def upload_test_case(self, problem_id, test_number, input_data, output_data):
        return self._get_manager().upload_test_case(
            self.container_name,
            problem_id,
            test_number,
            input_data,
            output_data,
        )

    def delete_problem_files(self, problem_id):
        return self._get_manager().empty_blob(self.container_name, problem_id)

    def upload_custom_checker(self, problem_id, file_name, file_content, mimetype='text/plain'):
        manager = self._get_manager()
        blob_name = f"test_cases/{problem_id}/{file_name}"
        content_bytes = (
            file_content.encode('utf-8')
            if isinstance(file_content, str)
            else bytes(file_content or b'')
        )
        blob_client = manager.blob_service_client.get_blob_client(
            container=self.container_name,
            blob=blob_name,
        )
        return blob_client.upload_blob(content_bytes, overwrite=True)


STORAGE_PROVIDERS = {
    'gdrive': GoogleDriveStorageAdapter,
    'azure': AzureStorageAdapter,
}


def get_storage_provider(provider=None, **kwargs):
    """
    Selects and returns the StorageProvider adapter configured by STORAGE_PROVIDER.

    Args:
        provider (str, optional): Explicit provider key ('gdrive' or 'azure').
            Defaults to settings.STORAGE_PROVIDER.
        **kwargs: Optional keyword arguments forwarded to the provider adapter.

    Returns:
        StorageProvider: An adapter implementing StorageProvider.

    Raises:
        ValueError: If the configured provider is not supported.
    """
    raw_provider = provider if provider is not None else getattr(settings, 'STORAGE_PROVIDER', 'gdrive')
    selected = (raw_provider or '').strip().lower()
    provider_cls = STORAGE_PROVIDERS.get(selected)
    if provider_cls is None:
        supported = "', '".join(sorted(STORAGE_PROVIDERS.keys()))
        raise ValueError(
            f"Unsupported STORAGE_PROVIDER: '{selected}'. Supported providers: '{supported}'."
        )
    return provider_cls(**kwargs)
