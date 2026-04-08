"""Customize storage backends for file fields.

This module has two functionalities:

1- Provide two custom storage classes to allow for Documents and Transcripts
to fetch media from dedicated S3-like buckets, and

2- Allow local development to use FileSystemStorage.


The former could be accomplished by just importing the `s3boto3` module like:

    from storages.backends import s3boto3

and defining two classes like:

    class DocumentStorage(s3boto3.S3Boto3Storage): ...

    class TranscriptStorage(s3boto3.S3Boto3Storage): ...


But, once we do the above, we need to define each `ImageField` in each model
(`DocumentImage` and `TranscriptPage`) to have their custom storage like:

    image = ImageField(..., storage=DocumentStorage(), ...)


Given the above, and in order to use the FileSystemStorage on local dev envs,
the settings have been defined so the generic setting have:

    DEFAULT_FILE_STORAGE = 'storages.backends.s3boto3.S3Boto3Storage'

but the dev settings have:

    DEFAULT_FILE_STORAGE = 'django.core.files.storage.FileSystemStorage'

So the new class `SettingsStorage` is effectively an instance of
`S3Boto3Storage` in all envs except on local where it's actually a
`FileSystemStorage` instance.

"""

from django.conf import settings
from django.utils.module_loading import import_string


SettingsStorage = import_string(settings.DEFAULT_FILE_STORAGE)

# Base URL for DigitalOcean Spaces
S3_BASE_URL = "https://sfo2.digitaloceanspaces.com"


class AuthorStorage(SettingsStorage):
    bucket_name = settings.AUTHORS_BUCKET
    default_acl = 'public-read'

    def url(self, name):
        """Generate URL with correct bucket name for local development."""
        if settings.LOCAL_DEVELOPMENT:
            return f"{S3_BASE_URL}/{self.bucket_name}/{name}"
        return super().url(name)


# DocumentStorage is pinned to S3Boto3Storage rather than SettingsStorage so
# that local-development environments can still serve page images from a real
# S3 bucket (e.g. nuremberg-jpgs) instead of an empty local media directory.
# In production this is functionally identical to inheriting from
# SettingsStorage, since DEFAULT_FILE_STORAGE is already S3Boto3Storage there.
import re  # noqa: E402

from botocore import UNSIGNED  # noqa: E402
from botocore.client import Config  # noqa: E402
from storages.backends.s3boto3 import S3Boto3Storage  # noqa: E402


# Filenames stored on DocumentImage are bare like "NRMB-HL52GQ-10_00001_0.jpg",
# but the nuremberg-jpgs S3 bucket nests them under
# "all_nuremberg_images/<barcode>/<volume>/<filename>". Parse the barcode and
# volume out of the NRMB filename itself so we can reconstruct the full key.
_NRMB_KEY_RE = re.compile(r"^NRMB-([^-/]+)-([^_/]+)_")


class DocumentStorage(S3Boto3Storage):
    bucket_name = settings.DOCUMENTS_BUCKET
    location = getattr(settings, "DOCUMENTS_S3_LOCATION", "")
    region_name = getattr(settings, "DOCUMENTS_AWS_S3_REGION_NAME", None) \
        or getattr(settings, "AWS_S3_REGION_NAME", None)
    endpoint_url = getattr(settings, "DOCUMENTS_AWS_S3_ENDPOINT_URL", None) \
        or getattr(settings, "AWS_S3_ENDPOINT_URL", None)
    default_acl = "public-read"
    querystring_auth = False
    # Setting custom_domain makes S3Boto3Storage.url() construct the URL as a
    # plain string instead of routing through boto3's generate_presigned_url(),
    # which would otherwise require AWS credentials just to build a public URL.
    custom_domain = getattr(settings, "DOCUMENTS_S3_CUSTOM_DOMAIN", None) \
        or "{}.s3.amazonaws.com".format(settings.DOCUMENTS_BUCKET)
    def _normalize_name(self, name):
        # If the stored name is a bare NRMB-* filename, expand it to the
        # nested <barcode>/<volume>/<filename> path used in the S3 bucket.
        if "/" not in name:
            m = _NRMB_KEY_RE.match(name)
            if m:
                barcode, volume = m.group(1), m.group(2)
                name = "{}/{}/{}".format(barcode, volume, name)
        return super()._normalize_name(name)

    def url(self, name, *args, **kwargs):
        # Legacy HLSL_* images live in a separate public S3 bucket
        # ("nuremberg-legacy-images" / "nuremberg-documents/") rather than the
        # main nuremberg-jpgs bucket. Dispatch by filename so both collections
        # render. Image width/height for these legacy files will fall back to
        # the model's 700x1000 defaults since boto can't read them from the
        # main bucket — that's fine for display purposes.
        base = name.rsplit("/", 1)[-1]
        if base.startswith("HLSL_"):
            return "https://nuremberg-legacy-images.s3.amazonaws.com/nuremberg-documents/{}".format(
                base
            )
        return super().url(name, *args, **kwargs)

    # The bucket is public — issue unsigned (anonymous) requests so boto3
    # doesn't refuse to fetch image metadata (width/height) when no AWS
    # credentials are present in the environment. django-storages 1.13
    # passes this through to botocore.client.Config(signature_version=...).
    signature_version = UNSIGNED

    def url(self, name):
        """Generate URL with correct bucket name for local development."""
        if settings.LOCAL_DEVELOPMENT:
            return f"{S3_BASE_URL}/{self.bucket_name}/{name}"
        return super().url(name)


class TranscriptStorage(SettingsStorage):
    bucket_name = settings.TRANSCRIPTS_BUCKET
    default_acl = 'public-read'

    def url(self, name):
        """Generate URL with correct bucket name for local development."""
        if settings.LOCAL_DEVELOPMENT:
            return f"{S3_BASE_URL}/{self.bucket_name}/{name}"
        return super().url(name)
