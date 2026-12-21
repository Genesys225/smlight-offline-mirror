"""Download core firmware from the vendor and upload it to the device.

SLZB-OS normally downloads its own update, which fails on networks without
Internet access. Home Assistant can do both halves instead: the vendor manual
documents installing an -ota.bin file, and the web interface of the device posts
that file to /esp32update as the multipart field "update".
"""

from collections.abc import Callable
from dataclasses import dataclass
import hashlib
from http import HTTPStatus
import struct
from typing import Any, override

from aiohttp import ClientError, ClientSession, ClientTimeout, MultipartWriter
from aiohttp.abc import AbstractStreamWriter
from aiohttp.payload import Payload
from awesomeversion import AwesomeVersion, AwesomeVersionException
from pysmlight import Api2
from pysmlight.exceptions import SmlightAuthError, SmlightConnectionError
from yarl import URL

from .const import LOGGER

VENDOR_DOMAIN = "smlight.tech"
MAX_IMAGE_SIZE = 16 * 1024 * 1024
DOWNLOAD_TIMEOUT = ClientTimeout(total=600, sock_connect=30, sock_read=60)
UPLOAD_TIMEOUT = ClientTimeout(total=600, sock_connect=30, sock_read=120)
UPLOAD_CHUNK_SIZE = 16 * 1024

# SLZB-OS 3.5.0 replaced /esp32update with another endpoint and authentication.
FIRST_VERSION_WITHOUT_UPLOAD = AwesomeVersion("3.5.0.dev0")

# ESP-IDF application image format
IMAGE_MAGIC = 0xE9
IMAGE_HEADER_SIZE = 24
SEGMENT_HEADER = struct.Struct("<II")
APP_DESCRIPTOR_OFFSET = 32
APP_DESCRIPTOR_MAGIC = 0xABCD5432
DIGEST_SIZE = 32
CHIP_ID_ESP32 = 0
CHIP_ID_ESP32_S3 = 9


class DirectUploadError(Exception):
    """Base class for errors of a direct upload."""


class FirmwareDownloadError(DirectUploadError):
    """The firmware could not be downloaded."""


class FirmwareImageError(DirectUploadError):
    """The downloaded file is not a valid update for the device."""


class FirmwareUploadError(DirectUploadError):
    """The device did not take the firmware."""


@dataclass(frozen=True, kw_only=True)
class FirmwareImage:
    """A verified firmware image."""

    data: bytes
    sha256: str
    name: str


def supports_direct_upload(version: str | None, legacy_api: int) -> bool:
    """Return if the installed SLZB-OS has the documented upload endpoint."""
    if legacy_api or not version:
        return False
    try:
        return AwesomeVersion(version.removeprefix("v")) < FIRST_VERSION_WITHOUT_UPLOAD
    except AwesomeVersionException:
        return False


def is_vendor_url(url: URL) -> bool:
    """Return if a URL is an HTTPS download from the vendor."""
    host = url.host or ""
    return (
        url.scheme == "https"
        and (host == VENDOR_DOMAIN or host.endswith(f".{VENDOR_DOMAIN}"))
        and url.port == 443
        and url.user is None
    )


def validate_image(data: bytes, *, u_device: bool) -> None:
    """Check that data is a complete, undamaged OTA image for the device.

    The catalog publishes neither a size nor a checksum. The image has its own:
    its segments define where it ends, and the SHA-256 of everything before
    follows there.
    """
    if len(data) < APP_DESCRIPTOR_OFFSET + 4 or data[0] != IMAGE_MAGIC:
        raise FirmwareImageError("it is not a firmware image")
    if struct.unpack_from("<I", data, APP_DESCRIPTOR_OFFSET)[0] != APP_DESCRIPTOR_MAGIC:
        raise FirmwareImageError("it is not an OTA image")
    chip_id = struct.unpack_from("<H", data, 12)[0]
    if chip_id != (CHIP_ID_ESP32_S3 if u_device else CHIP_ID_ESP32):
        raise FirmwareImageError("it is for another model")
    if data[23] != 1:
        raise FirmwareImageError("it has no digest")

    end = IMAGE_HEADER_SIZE
    for _ in range(data[1]):
        if end + SEGMENT_HEADER.size > len(data):
            raise FirmwareImageError("it is incomplete")
        end += SEGMENT_HEADER.size + SEGMENT_HEADER.unpack_from(data, end)[1]
    # A checksum byte ends the last block of 16 bytes
    end = (end // 16 + 1) * 16
    if len(data) != end + DIGEST_SIZE:
        raise FirmwareImageError("its size is wrong")
    if hashlib.sha256(memoryview(data)[:end]).digest() != data[end:]:
        raise FirmwareImageError("its digest does not match")


async def async_download_firmware(
    session: ClientSession, link: str | None, *, u_device: bool
) -> FirmwareImage:
    """Download a firmware from the vendor and verify it."""
    try:
        url = URL(link or "")
        allowed = is_vendor_url(url)
    except ValueError:
        allowed = False
    if not allowed:
        raise FirmwareDownloadError("the catalog does not link to the vendor")

    data = bytearray()
    try:
        async with session.get(
            url, allow_redirects=False, timeout=DOWNLOAD_TIMEOUT
        ) as response:
            if response.status != HTTPStatus.OK:
                raise FirmwareDownloadError(f"HTTP status {response.status}")
            async for chunk in response.content.iter_chunked(64 * 1024):
                data += chunk
                if len(data) > MAX_IMAGE_SIZE:
                    raise FirmwareDownloadError("the file is too large")
    except (ClientError, TimeoutError) as err:
        raise FirmwareDownloadError(str(err) or type(err).__name__) from err

    content = bytes(data)
    validate_image(content, u_device=u_device)
    image = FirmwareImage(
        data=content, sha256=hashlib.sha256(content).hexdigest(), name=url.name
    )
    LOGGER.debug(
        "Downloaded %s: %s bytes, SHA-256 %s", image.name, len(content), image.sha256
    )
    return image


class _FirmwarePayload(Payload):
    """Send an image in chunks and hash what is sent.

    The size is known up front, so the request has a Content-Length. The web
    server of the device does not take chunked requests.
    """

    _value: bytes

    def __init__(self, data: bytes, on_progress: Callable[[int], None]) -> None:
        """Initialize the payload."""
        super().__init__(data, content_type="application/octet-stream")
        self._size = len(data)
        self._on_progress = on_progress
        self.sent = 0
        self.sent_sha256 = ""

    @override
    def decode(self, encoding: str = "utf-8", errors: str = "strict") -> str:
        """Refuse to return a binary image as text."""
        raise TypeError("Unable to decode.")

    @override
    async def write(self, writer: AbstractStreamWriter) -> None:
        """Write the image."""
        digest = hashlib.sha256()
        self.sent = 0
        percentage = -1
        for start in range(0, len(self._value), UPLOAD_CHUNK_SIZE):
            chunk = self._value[start : start + UPLOAD_CHUNK_SIZE]
            await writer.write(chunk)
            digest.update(chunk)
            self.sent += len(chunk)
            if (current := self.sent * 100 // len(self._value)) != percentage:
                percentage = current
                self._on_progress(percentage)
        self.sent_sha256 = digest.hexdigest()


async def async_upload_firmware(
    client: Api2, image: FirmwareImage, on_progress: Callable[[int], None]
) -> None:
    """Upload a verified image to the device, which installs it and restarts."""
    assert client.session is not None
    payload = _FirmwarePayload(image.data, on_progress)
    payload.set_content_disposition("form-data", name="update", filename=image.name)
    form = MultipartWriter("form-data")
    form.append_payload(payload)
    headers: dict[str, Any] = {"Authorization": client.auth} if client.auth else {}

    status: int | None = None
    try:
        async with client.session.post(
            f"http://{client.host}/esp32update",
            data=form,
            headers=headers,
            allow_redirects=False,
            timeout=UPLOAD_TIMEOUT,
        ) as response:
            status = response.status
    except (ClientError, TimeoutError) as err:
        if payload.sent != len(image.data):
            raise SmlightConnectionError(
                f"upload stopped after {payload.sent} of {len(image.data)} bytes"
            ) from err
        # The restart can cut off the answer, the version tells what happened.
        LOGGER.debug("No answer to the firmware upload: %r", err)

    if status == HTTPStatus.UNAUTHORIZED:
        raise SmlightAuthError("Authentication Error")
    if status is not None and not 200 <= status < 300:
        raise FirmwareUploadError(f"HTTP status {status}")
    if payload.sent_sha256 != image.sha256:
        raise FirmwareUploadError("the sent bytes differ from the download")
    LOGGER.debug(
        "Uploaded %s to %s: %s bytes, SHA-256 %s, HTTP status %s",
        image.name,
        client.host,
        payload.sent,
        payload.sent_sha256,
        status,
    )
