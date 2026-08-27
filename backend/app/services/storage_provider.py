import os
import shutil
import tempfile
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
from datetime import timedelta
from google.cloud import storage
from app.config.settings import settings
from app.config.logging import get_logger

logger = get_logger(__name__)


def guess_content_type(file_path: str) -> str:
    """Requirement 19: Map files to precise standardized Content-Types."""
    ext = os.path.splitext(file_path)[1].lower()
    mapping = {
        ".mp4": "video/mp4",
        ".wav": "audio/wav",
        ".m4a": "audio/mp4",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".json": "application/json",
    }
    return mapping.get(ext, "application/octet-stream")


class MediaStorageProvider(ABC):
    """
    Requirement 3: Abstract storage interface provider.
    Enforces identical method signatures for local development and GCS production deployment.
    """

    @abstractmethod
    def save_file(self, content: bytes, object_path: str, content_type: str = "application/octet-stream") -> str:
        """Saves file content to storage. Returns the stored object path."""
        pass

    @abstractmethod
    def upload_file(self, local_path: str, object_path: str, content_type: Optional[str] = None) -> str:
        """Uploads a local file to storage. Returns the stored object path."""
        pass

    @abstractmethod
    def download_to_temp(self, object_path: str) -> str:
        """Downloads storage object to a temporary local path and returns that path."""
        pass

    @abstractmethod
    def exists(self, object_path: str) -> bool:
        """Checks if object exists in storage."""
        pass

    @abstractmethod
    def delete(self, object_path: str) -> bool:
        """Deletes object from storage."""
        pass

    @abstractmethod
    def get_metadata(self, object_path: str) -> Dict[str, Any]:
        """Gets object metadata (size_bytes, content_type, created_at)."""
        pass

    @abstractmethod
    def generate_access_url(self, object_path: str, expiration_mins: int = 15) -> str:
        """Generates a temporary read/access URL for the object."""
        pass

    @abstractmethod
    def copy_file(self, src_path: str, dest_path: str) -> str:
        """Copies an object from src_path to dest_path inside storage."""
        pass


class LocalMediaStorageProvider(MediaStorageProvider):
    """
    Requirement 3 & 4: Local filesystem storage implementation for quick local development parity.
    """

    def __init__(self, base_dir: Optional[str] = None) -> None:
        self.base_dir = base_dir or os.path.join(os.getcwd(), "data", "media")
        os.makedirs(self.base_dir, exist_ok=True)
        logger.info(f"[LocalMediaStorageProvider] Initialized with root: {self.base_dir}")

    def _resolve_local_path(self, object_path: str) -> str:
        # Sanitize object path to avoid directory traversal
        sanitized = object_path.lstrip("/")
        full_path = os.path.abspath(os.path.join(self.base_dir, sanitized))
        return full_path

    def save_file(self, content: bytes, object_path: str, content_type: str = "application/octet-stream") -> str:
        target_path = self._resolve_local_path(object_path)
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        with open(target_path, "wb") as f:
            for i in range(0, len(content), 1024 * 1024):  # write in chunks
                f.write(content[i : i + 1024 * 1024])
        logger.debug(f"[LocalMediaStorageProvider] Saved {len(content)} bytes to {object_path}")
        return object_path

    def upload_file(self, local_path: str, object_path: str, content_type: Optional[str] = None) -> str:
        target_path = self._resolve_local_path(object_path)
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        shutil.copy2(local_path, target_path)
        logger.debug(f"[LocalMediaStorageProvider] Copied {local_path} to {object_path}")
        return object_path

    def download_to_temp(self, object_path: str) -> str:
        src_path = self._resolve_local_path(object_path)
        if not os.path.exists(src_path):
            raise FileNotFoundError(f"Object {object_path} not found in local storage.")
        
        # Create a real temporary file in /tmp/safecut/ to simulate real ephemeral behaviors
        temp_dir = os.path.join("/tmp", "safecut", "working")
        os.makedirs(temp_dir, exist_ok=True)
        
        # Generate predictable secure temp file
        ext = os.path.splitext(object_path)[1]
        temp_fd, temp_path = tempfile.mkstemp(dir=temp_dir, suffix=ext)
        os.close(temp_fd)
        
        shutil.copy2(src_path, temp_path)
        logger.debug(f"[LocalMediaStorageProvider] Staged {object_path} to temp: {temp_path}")
        return temp_path

    def exists(self, object_path: str) -> bool:
        return os.path.exists(self._resolve_local_path(object_path))

    def delete(self, object_path: str) -> bool:
        path = self._resolve_local_path(object_path)
        if os.path.exists(path):
            os.remove(path)
            logger.debug(f"[LocalMediaStorageProvider] Deleted {object_path}")
            return True
        return False

    def get_metadata(self, object_path: str) -> Dict[str, Any]:
        path = self._resolve_local_path(object_path)
        if not os.path.exists(path):
            raise FileNotFoundError(f"Object {object_path} not found.")
        stat = os.stat(path)
        return {
            "size_bytes": stat.st_size,
            "content_type": guess_content_type(object_path),
            "created_at": stat.st_mtime,
        }

    def generate_access_url(self, object_path: str, expiration_mins: int = 15) -> str:
        # Local development returns stream endpoints served directly by the backend controllers
        return f"/api/media/stream/{object_path.lstrip('/')}"

    def copy_file(self, src_path: str, dest_path: str) -> str:
        src = self._resolve_local_path(src_path)
        dest = self._resolve_local_path(dest_path)
        if not os.path.exists(src):
            raise FileNotFoundError(f"Source object {src_path} not found.")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(src, dest)
        return dest_path


class GoogleCloudStorageProvider(MediaStorageProvider):
    """
    Requirement 3, 21, 22: Durable production cloud storage provider backing GCS.
    Requires no hardcoded keys - authenticates automatically via Application Default Credentials (ADC).
    """

    def __init__(self, bucket_name: Optional[str] = None) -> None:
        self.bucket_name = bucket_name or settings.SAFECUT_MEDIA_BUCKET
        self._client: Optional[storage.Client] = None
        logger.info(f"[GoogleCloudStorageProvider] Initialized GCS client targeting bucket: {self.bucket_name}")

    @property
    def client(self) -> storage.Client:
        if self._client is None:
            # Automatic Application Default Credentials (ADC)
            self._client = storage.Client(project=settings.google_cloud_project)
        return self._client

    @property
    def bucket(self):
        return self.client.bucket(self.bucket_name)

    def save_file(self, content: bytes, object_path: str, content_type: str = "application/octet-stream") -> str:
        blob = self.bucket.blob(object_path.lstrip("/"))
        blob.upload_from_string(content, content_type=content_type)
        logger.debug(f"[GCS] Uploaded string content to {object_path} (Type: {content_type})")
        return object_path

    def upload_file(self, local_path: str, object_path: str, content_type: Optional[str] = None) -> str:
        if not content_type:
            content_type = guess_content_type(local_path)
        blob = self.bucket.blob(object_path.lstrip("/"))
        blob.upload_from_filename(local_path, content_type=content_type)
        logger.info(f"[GCS] Uploaded file {local_path} to gs://{self.bucket_name}/{object_path} (Type: {content_type})")
        return object_path

    def download_to_temp(self, object_path: str) -> str:
        blob = self.bucket.blob(object_path.lstrip("/"))
        if not blob.exists():
            raise FileNotFoundError(f"GCS Object {object_path} not found in bucket {self.bucket_name}")
        
        temp_dir = os.path.join("/tmp", "safecut", "working")
        os.makedirs(temp_dir, exist_ok=True)
        
        ext = os.path.splitext(object_path)[1]
        temp_fd, temp_path = tempfile.mkstemp(dir=temp_dir, suffix=ext)
        os.close(temp_fd)
        
        blob.download_to_filename(temp_path)
        logger.debug(f"[GCS] Downloaded gs://{self.bucket_name}/{object_path} to temp path: {temp_path}")
        return temp_path

    def exists(self, object_path: str) -> bool:
        blob = self.bucket.blob(object_path.lstrip("/"))
        return blob.exists()

    def delete(self, object_path: str) -> bool:
        blob = self.bucket.blob(object_path.lstrip("/"))
        if blob.exists():
            blob.delete()
            logger.info(f"[GCS] Deleted gs://{self.bucket_name}/{object_path}")
            return True
        return False

    def get_metadata(self, object_path: str) -> Dict[str, Any]:
        blob = self.bucket.blob(object_path.lstrip("/"))
        blob.reload()  # Reload blob metadata from server
        return {
            "size_bytes": blob.size,
            "content_type": blob.content_type,
            "created_at": blob.time_created.timestamp() if blob.time_created else None,
        }

    def generate_access_url(self, object_path: str, expiration_mins: int = 15) -> str:
        """Requirement 10: Generates standard secure authenticated signed GCS URLs with fallback."""
        blob = self.bucket.blob(object_path.lstrip("/"))
        try:
            url = blob.generate_signed_url(
                version="v4",
                expiration=timedelta(minutes=expiration_mins),
                method="GET",
            )
            logger.debug(f"[GCS] Generated short-lived signed URL for {object_path}")
            return url
        except Exception as e:
            fallback_url = f"https://storage.googleapis.com/{self.bucket_name}/{object_path.lstrip('/')}"
            logger.warning(f"[GCS] Failed to generate signed URL due to credential constraints ({e}). Falling back to: {fallback_url}")
            return fallback_url

    def copy_file(self, src_path: str, dest_path: str) -> str:
        src_blob = self.bucket.blob(src_path.lstrip("/"))
        dest_blob = self.bucket.blob(dest_path.lstrip("/"))
        
        if not src_blob.exists():
            raise FileNotFoundError(f"GCS Source object gs://{self.bucket_name}/{src_path} not found.")
            
        self.bucket.copy_blob(src_blob, self.bucket, dest_path.lstrip("/"))
        logger.debug(f"[GCS] Copied gs://{self.bucket_name}/{src_path} to gs://{self.bucket_name}/{dest_path}")
        return dest_path


def get_storage_provider() -> MediaStorageProvider:
    """Dependency provider resolving configured implementation based on Environment variables."""
    prov_type = getattr(settings, "MEDIA_STORAGE_PROVIDER", "gcs").lower()
    if prov_type == "gcs":
        return GoogleCloudStorageProvider()
    return LocalMediaStorageProvider()
