"""HTTP requests through the QGIS network stack (proxy and certificates of the user)."""
import json

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest
from qgis.core import QgsBlockingNetworkRequest


class DownloadError(Exception):
    """A request failed or returned something unexpected."""


class Cancelled(Exception):
    """The user cancelled the download."""


def get(url, feedback=None):
    """Return the body of url as bytes. Safe to call from a background task."""
    request = QgsBlockingNetworkRequest()
    error = request.get(QNetworkRequest(QUrl(url)), False, feedback)
    if feedback is not None and feedback.isCanceled():
        raise Cancelled()
    if error != QgsBlockingNetworkRequest.ErrorCode.NoError:
        raise DownloadError(request.errorMessage())
    return bytes(request.reply().content())


def get_json(url, feedback=None):
    """Return the decoded JSON body of url."""
    try:
        return json.loads(get(url, feedback).decode('utf-8'))
    except ValueError as error:
        raise DownloadError('Unexpected answer from {}'.format(QUrl(url).host())) from error
