"""Domain exceptions."""


class LetheError(Exception):
    """Base exception for expected Lethe failures."""


class DatasetDetectionError(LetheError):
    """Raised when a directory is not a supported dataset."""


class DatasetValidationError(LetheError):
    """Raised when a detected dataset is structurally invalid."""


class UnsafeDatasetError(LetheError):
    """Raised when a dataset contains unsafe filesystem entries."""


class MediaDependencyError(LetheError):
    """Raised when optional media dependencies are missing or unusable."""


class ScanError(LetheError):
    """Raised when a scan cannot be started or reported."""


class PassportError(LetheError):
    """Raised when a Dataset Passport cannot be created, loaded or canonicalized."""
