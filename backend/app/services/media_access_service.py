import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional
from app.config.settings import settings
from app.services.media_storage_service import MediaStorageService
from app.services.storage_provider import GoogleCloudStorageProvider
from google.auth import impersonated_credentials
from google.auth import default as auth_default

logger = logging.getLogger(__name__)

class MediaSigningUnavailableException(Exception):
    """Custom exception when GCS media signing is completely unavailable or misconfigured."""
    def __init__(self, message: str = "SafeCut could not create secure video playback access."):
        super().__init__(message)
        self.error_code = "MEDIA_SIGNING_UNAVAILABLE"
        self.message = message


class MediaAccessService:
    """
    Requirement 4, 5, 6, 7: Centralized signed URL and authenticated media proxy manager.
    Supports secure IAM service account signing and local developer proxy fallback.
    """
    def __init__(self, storage_service: MediaStorageService) -> None:
        self.storage_service = storage_service

    def verify_signing_account_exists(self) -> bool:
        """Requirement 10: At first media use or startup, verify configured signing SA exists in IAM."""
        target_sa = getattr(settings, "SAFECUT_SIGNING_SERVICE_ACCOUNT", None)
        if not target_sa:
            return True
            
        try:
            creds, project = auth_default()
            if hasattr(creds, "with_scopes"):
                try:
                    creds = creds.with_scopes(["https://www.googleapis.com/auth/cloud-platform"])
                except Exception:
                    pass
            
            from google.auth.transport.requests import AuthorizedSession
            session = AuthorizedSession(creds)
            url = f"https://iam.googleapis.com/v1/projects/-/serviceAccounts/{target_sa}"
            response = session.get(url)
            
            if response.status_code == 200:
                logger.info(f"[GCS Media Access] signing_service_account={target_sa} status=available")
                return True
            elif response.status_code == 404:
                logger.error(f"[GCS Media Access] signing_service_account={target_sa} status=NOT_FOUND")
                return False
            else:
                logger.warning(f"[GCS Media Access] Service account verification request returned {response.status_code}: {response.text}")
                return True
        except Exception as e:
            logger.warning(f"[GCS Media Access] Exception checking service account existence: {e}")
            return True

    def generate_playback_url(
        self, 
        video_id: str, 
        object_key: str, 
        expiration_mins: int = 30,
        is_render: bool = False,
        render_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Determines the optimal secure temporary playback strategy and generates URLs.
        Strategies: GCS_SIGNED_URL or LOCAL_DEV_PLAYBACK.
        """
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=expiration_mins)).isoformat()
        
        # Build local dev url based on type
        if is_render and render_id:
            dev_url = f"/api/visual-renders/{render_id}/output"
        else:
            dev_url = f"/api/videos/{video_id}/source"

        if settings.MEDIA_STORAGE_PROVIDER != "gcs":
            return {
                "url": dev_url,
                "access_strategy": "LOCAL_DEV_PLAYBACK",
                "expires_at": expires_at,
                "content_type": "video/mp4",
            }

        # Validate configured Service Account exists
        target_sa = getattr(settings, "SAFECUT_SIGNING_SERVICE_ACCOUNT", None)
        if target_sa:
            if not self.verify_signing_account_exists():
                raise MediaSigningUnavailableException("Configured media signing service account does not exist.")

        provider = self.storage_service.provider
        if isinstance(provider, GoogleCloudStorageProvider):
            try:
                if target_sa:
                    logger.info(f"[GCS Media Access] Impersonating signing service account: {target_sa}")
                    creds, project = auth_default()
                    
                    impersonated_creds = impersonated_credentials.Credentials(
                        source_credentials=creds,
                        target_principal=target_sa,
                        target_scopes=["https://www.googleapis.com/auth/cloud-platform"],
                    )
                    
                    from google.cloud import storage as gcs_storage
                    signing_client = gcs_storage.Client(
                        project=settings.google_cloud_project,
                        credentials=impersonated_creds
                    )
                    signing_bucket = signing_client.bucket(provider.bucket_name)
                    blob = signing_bucket.blob(object_key.lstrip("/"))
                    
                    signed_url = blob.generate_signed_url(
                        version="v4",
                        expiration=timedelta(minutes=expiration_mins),
                        method="GET",
                        service_account_email=target_sa,
                    )
                    return {
                        "url": signed_url,
                        "access_strategy": "GCS_SIGNED_URL",
                        "expires_at": expires_at,
                        "content_type": "video/mp4",
                    }
                else:
                    blob = provider.bucket.blob(object_key.lstrip("/"))
                    signed_url = blob.generate_signed_url(
                        version="v4",
                        expiration=timedelta(minutes=expiration_mins),
                        method="GET",
                    )
                    return {
                        "url": signed_url,
                        "access_strategy": "GCS_SIGNED_URL",
                        "expires_at": expires_at,
                        "content_type": "video/mp4",
                    }
            except Exception as e:
                logger.error(f"[GCS Media Access] GCS signing failed due to credential constraints ({e})")
                raise MediaSigningUnavailableException(f"GCS signing failed: {e}")
         
        raise MediaSigningUnavailableException("No valid GCS storage provider configured for secure signing.")

    def generate_download_url(
        self,
        object_key: str,
        filename: str,
        expiration_mins: int = 30,
    ) -> Dict[str, Any]:
        """
        Requirement: Generates a short-lived GCS signed URL optimized for attachment download.
        Includes response_disposition: attachment; filename="..." and response_type: video/mp4.
        """
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=expiration_mins)).isoformat()
        
        # Build local dev url fallback if provider is local
        if settings.MEDIA_STORAGE_PROVIDER != "gcs":
            return {
                "url": f"/api/visual-renders/download-file?path={object_key}&filename={filename}",
                "access_strategy": "LOCAL_DEV_PLAYBACK",
                "expires_at": expires_at,
                "content_type": "video/mp4",
            }

        target_sa = getattr(settings, "SAFECUT_SIGNING_SERVICE_ACCOUNT", None)
        if target_sa:
            if not self.verify_signing_account_exists():
                raise MediaSigningUnavailableException("Configured media signing service account does not exist.")

        provider = self.storage_service.provider
        if isinstance(provider, GoogleCloudStorageProvider):
            try:
                disposition = f'attachment; filename="{filename}"'
                
                if target_sa:
                    logger.info(f"[GCS Media Access] Impersonating signing service account for download: {target_sa}")
                    creds, project = auth_default()
                    impersonated_creds = impersonated_credentials.Credentials(
                        source_credentials=creds,
                        target_principal=target_sa,
                        target_scopes=["https://www.googleapis.com/auth/cloud-platform"],
                    )
                    
                    from google.cloud import storage as gcs_storage
                    signing_client = gcs_storage.Client(
                        project=settings.google_cloud_project,
                        credentials=impersonated_creds
                    )
                    signing_bucket = signing_client.bucket(provider.bucket_name)
                    blob = signing_bucket.blob(object_key.lstrip("/"))
                    
                    signed_url = blob.generate_signed_url(
                        version="v4",
                        expiration=timedelta(minutes=expiration_mins),
                        method="GET",
                        service_account_email=target_sa,
                        response_type="video/mp4",
                        response_disposition=disposition,
                    )
                    return {
                        "url": signed_url,
                        "access_strategy": "GCS_SIGNED_URL",
                        "expires_at": expires_at,
                        "content_type": "video/mp4",
                    }
                else:
                    blob = provider.bucket.blob(object_key.lstrip("/"))
                    signed_url = blob.generate_signed_url(
                        version="v4",
                        expiration=timedelta(minutes=expiration_mins),
                        method="GET",
                        response_type="video/mp4",
                        response_disposition=disposition,
                    )
                    return {
                        "url": signed_url,
                        "access_strategy": "GCS_SIGNED_URL",
                        "expires_at": expires_at,
                        "content_type": "video/mp4",
                    }
            except Exception as e:
                logger.error(f"[GCS Media Access] GCS download signing failed: {e}")
                raise MediaSigningUnavailableException(f"GCS signing failed: {e}")

        raise MediaSigningUnavailableException("No valid GCS storage provider configured for secure signing.")
