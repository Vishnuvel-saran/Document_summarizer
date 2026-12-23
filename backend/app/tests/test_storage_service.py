from app.services.storage_service import SupabaseStorageService


class StorageNotFoundError(Exception):
    status_code = 404


class StorageUnavailableError(Exception):
    status_code = 503


def test_missing_storage_object_is_treated_as_already_deleted() -> None:
    assert SupabaseStorageService._is_not_found(StorageNotFoundError())


def test_other_storage_errors_are_not_treated_as_success() -> None:
    assert not SupabaseStorageService._is_not_found(StorageUnavailableError())
