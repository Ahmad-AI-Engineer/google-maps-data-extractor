import base64
import ctypes
import ctypes.wintypes
import json
import mimetypes
import os
import platform
import sys
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen


ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent))
KEY_FILE = DATA_DIR / ".google_maps_key.enc"
PORT = int(os.environ.get("PORT", "3000"))
HOST = os.environ.get("HOST", "localhost")
API_USAGE_LIMIT = 5000

JAPAN_BOUNDS = {
    "low": {"latitude": 24.0, "longitude": 122.9},
    "high": {"latitude": 45.7, "longitude": 153.99},
}

FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.location",
        "places.rating",
        "places.userRatingCount",
        "places.googleMapsUri",
        "places.websiteUri",
        "places.nationalPhoneNumber",
        "places.internationalPhoneNumber",
        "places.businessStatus",
        "places.primaryType",
        "places.types",
        "places.priceLevel",
        "places.regularOpeningHours",
        "nextPageToken",
        "searchUri",
    ]
)
TEST_FIELD_MASK = "places.id"


def load_env(path):
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


load_env(Path(__file__).resolve().parent / ".env")
load_env(ROOT_DIR / ".env")


class MapsDataViewerHandler(BaseHTTPRequestHandler):
    server_version = "MapsDataViewer/1.0"

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/api/health":
            self.send_json(200, {"ok": True})
            return

        if parsed.path == "/api/config":
            api_key = get_api_key()
            self.send_json(
                200,
                {
                    "mapsBrowserKey": os.environ.get("GOOGLE_MAPS_BROWSER_KEY")
                    or api_key
                    or "",
                    "hasApiKey": bool(api_key),
                    "keySource": get_key_source(),
                },
            )
            return

        if parsed.path == "/api/key-status":
            key_record = load_key_record()
            api_key = get_api_key()
            has_api_key = bool(api_key)
            self.send_json(
                200,
                {
                    "hasApiKey": has_api_key,
                    "keySource": get_key_source(),
                    "maskedApiKey": (
                        key_record.get("maskedApiKey", "") if key_record else ""
                    )
                    or mask_api_key(api_key),
                    "connectedAt": key_record.get("connectedAt", "") if key_record else "",
                    "callCount": key_record.get("callCount", 0) if key_record else 0,
                    "usageLimit": API_USAGE_LIMIT,
                },
            )
            return

        self.serve_static(parsed.path)

    def do_POST(self):
        parsed = urlparse(self.path)

        if parsed.path == "/api/search":
            try:
                body = self.read_json_body()
                self.handle_search(body)
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except Exception as error:
                self.log_error("Unexpected error: %s", error)
                self.send_json(
                    500,
                    {"error": "Unexpected server error.", "detail": str(error)},
                )
            return

        if parsed.path == "/api/key/test":
            try:
                body = self.read_json_body()
                self.handle_key_test(body)
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except Exception as error:
                self.log_error("Unexpected error: %s", error)
                self.send_json(
                    500,
                    {"error": "Unexpected server error.", "detail": str(error)},
                )
            return

        else:
            self.send_json(404, {"error": "Not found"})
            return

    def handle_search(self, body):
        api_key = get_api_key()
        if not api_key:
            self.send_json(
                500,
                {
                    "error": (
                        "Google Maps API key is missing. Open Connect API, "
                        "enter your key, and test it."
                    )
                },
            )
            return

        query = str(body.get("query", "")).strip()
        if not query:
            self.send_json(400, {"error": "Enter a search query."})
            return

        request_body = {
            "textQuery": query,
            "pageSize": int(clamp(body.get("pageSize", 20), 1, 20)),
            "languageCode": str(body.get("languageCode") or "en"),
            "regionCode": str(body.get("regionCode") or "JP"),
        }

        if body.get("pageToken"):
            request_body["pageToken"] = str(body["pageToken"])

        if body.get("restrictToJapan") is True:
            request_body["locationRestriction"] = {"rectangle": JAPAN_BOUNDS}

        if body.get("openNow") is True:
            request_body["openNow"] = True

        if body.get("minRating") not in (None, ""):
            request_body["minRating"] = clamp(body["minRating"], 0, 5)

        if body.get("includedType"):
            request_body["includedType"] = str(body["includedType"])
            request_body["strictTypeFiltering"] = True

        google_payload, status = call_places_text_search(api_key, request_body)
        increment_api_call_count()
        if status != 200:
            detail = google_payload.get("error", google_payload)
            if isinstance(detail, dict):
                detail = detail.get("message") or detail
            self.send_json(
                status,
                {"error": "Google Places API request failed.", "detail": detail},
            )
            return

        self.send_json(
            200,
            {
                "places": [
                    normalize_place(place)
                    for place in google_payload.get("places", [])
                ],
                "nextPageToken": google_payload.get("nextPageToken", ""),
                "searchUri": google_payload.get("searchUri", ""),
            },
        )

    def handle_key_test(self, body):
        api_key = str(body.get("apiKey") or "").strip()
        if not api_key:
            self.send_json(400, {"error": "Enter a Google Maps API key."})
            return

        test_body = {
            "textQuery": "pizza in Japan",
            "pageSize": 1,
            "languageCode": "en",
            "regionCode": "JP",
        }
        google_payload, status = call_places_text_search(
            api_key,
            test_body,
            field_mask=TEST_FIELD_MASK,
        )

        if status != 200:
            detail = google_payload.get("error", google_payload)
            if isinstance(detail, dict):
                detail = detail.get("message") or detail
            self.send_json(
                status,
                {
                    "error": "API key test failed.",
                    "detail": detail,
                    "encrypted": False,
                },
            )
            return

        save_encrypted_api_key(api_key, initial_call_count=1)
        os.environ["GOOGLE_MAPS_API_KEY"] = api_key
        self.send_json(
            200,
            {
                "ok": True,
                "message": "API key tested successfully and encrypted.",
                "encrypted": True,
                "keySource": "encrypted",
                "maskedApiKey": mask_api_key(api_key),
            },
        )

    def serve_static(self, request_path):
        clean_path = "/index.html" if request_path == "/" else request_path
        relative_path = unquote(clean_path).lstrip("/")
        file_path = (FRONTEND_DIR / relative_path).resolve()

        if not is_relative_to(file_path, FRONTEND_DIR.resolve()):
            self.send_text(403, "Forbidden")
            return

        if not file_path.is_file():
            self.send_text(404, "Not found")
            return

        content_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        data = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_json_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length > 1_000_000:
            raise ValueError("Request body too large.")

        raw_body = self.rfile.read(length).decode("utf-8") if length else "{}"
        try:
            return json.loads(raw_body)
        except json.JSONDecodeError as error:
            raise ValueError("Invalid JSON body.") from error

    def send_json(self, status, payload):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_text(self, status, text):
        data = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def call_places_text_search(api_key, request_body, field_mask=FIELD_MASK):
    data = json.dumps(request_body).encode("utf-8")
    request = Request(
        "https://places.googleapis.com/v1/places:searchText",
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": field_mask,
        },
    )

    try:
        with urlopen(request, timeout=25) as response:
            response_data = response.read().decode("utf-8")
            return json.loads(response_data or "{}"), response.status
    except HTTPError as error:
        response_data = error.read().decode("utf-8")
        try:
            payload = json.loads(response_data or "{}")
        except json.JSONDecodeError:
            payload = {"error": response_data}
        return payload, error.code
    except URLError as error:
        return {"error": str(error.reason)}, 502


def normalize_place(place):
    display_name = place.get("displayName") or {}
    location = place.get("location") or {}
    opening_hours = place.get("regularOpeningHours") or {}

    return {
        "id": place.get("id", ""),
        "name": display_name.get("text", ""),
        "address": place.get("formattedAddress", ""),
        "latitude": location.get("latitude"),
        "longitude": location.get("longitude"),
        "rating": place.get("rating"),
        "reviewCount": place.get("userRatingCount"),
        "phone": place.get("nationalPhoneNumber")
        or place.get("internationalPhoneNumber", ""),
        "website": place.get("websiteUri", ""),
        "googleMapsUrl": place.get("googleMapsUri", ""),
        "status": place.get("businessStatus", ""),
        "primaryType": place.get("primaryType", ""),
        "types": place.get("types", []),
        "priceLevel": place.get("priceLevel", ""),
        "openingHours": opening_hours.get("weekdayDescriptions", []),
    }


def clamp(value, minimum, maximum):
    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        return minimum

    return min(max(numeric_value, minimum), maximum)


def is_relative_to(path, parent):
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def get_api_key():
    encrypted_key = load_encrypted_api_key()
    if encrypted_key:
        return encrypted_key
    return os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()


def get_key_source():
    if KEY_FILE.exists() and load_encrypted_api_key():
        return "encrypted"
    if os.environ.get("GOOGLE_MAPS_API_KEY", "").strip():
        return "env"
    return "missing"


def save_encrypted_api_key(api_key, initial_call_count=0):
    payload = {
        "version": 1,
        "provider": encryption_provider(),
        "ciphertext": encrypt_secret(api_key),
        "maskedApiKey": mask_api_key(api_key),
        "connectedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "callCount": initial_call_count,
    }
    KEY_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def load_encrypted_api_key():
    record = load_key_record()
    if not record:
        return ""

    try:
        return decrypt_secret(record["ciphertext"], record.get("provider", ""))
    except Exception:
        return ""


def load_key_record():
    if not KEY_FILE.exists():
        return {}

    try:
        record = json.loads(KEY_FILE.read_text(encoding="utf-8"))
        changed = False
        if "maskedApiKey" not in record:
            api_key = decrypt_secret(record["ciphertext"], record.get("provider", ""))
            record["maskedApiKey"] = mask_api_key(api_key)
            changed = True
        if "connectedAt" not in record:
            record["connectedAt"] = ""
            changed = True
        if "callCount" not in record:
            record["callCount"] = 0
            changed = True
        if changed:
            KEY_FILE.write_text(json.dumps(record, indent=2), encoding="utf-8")
        return record
    except Exception:
        return {}


def increment_api_call_count():
    record = load_key_record()
    if not record or not load_encrypted_api_key():
        return

    record["callCount"] = int(record.get("callCount", 0)) + 1
    KEY_FILE.write_text(json.dumps(record, indent=2), encoding="utf-8")


def mask_api_key(api_key):
    if not api_key:
        return ""
    if len(api_key) <= 10:
        return f"{api_key[:2]}...{api_key[-2:]}"
    return f"{api_key[:6]}...{api_key[-4:]}"


def encryption_provider():
    if platform.system().lower() == "windows":
        return "windows-dpapi"
    return "local-file"


def encrypt_secret(secret):
    if encryption_provider() == "windows-dpapi":
        return dpapi_encrypt(secret)
    return base64.b64encode(secret.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext, provider):
    if provider == "windows-dpapi":
        return dpapi_decrypt(ciphertext)
    return base64.b64decode(ciphertext.encode("ascii")).decode("utf-8")


class DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.c_void_p),
    ]


def make_blob(data):
    buffer = ctypes.create_string_buffer(data)
    blob = DataBlob(len(data), ctypes.cast(buffer, ctypes.c_void_p))
    return blob, buffer


def dpapi_encrypt(secret):
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    configure_dpapi(crypt32, kernel32)
    input_blob, input_buffer = make_blob(secret.encode("utf-8"))
    output_blob = DataBlob()

    if not crypt32.CryptProtectData(
        ctypes.byref(input_blob),
        "Google Maps Data Viewer",
        None,
        None,
        None,
        0,
        ctypes.byref(output_blob),
    ):
        raise ctypes.WinError()

    try:
        encrypted = ctypes.string_at(output_blob.pbData, output_blob.cbData)
        return base64.b64encode(encrypted).decode("ascii")
    finally:
        kernel32.LocalFree(output_blob.pbData)
        _ = input_buffer


def dpapi_decrypt(ciphertext):
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    configure_dpapi(crypt32, kernel32)
    encrypted = base64.b64decode(ciphertext.encode("ascii"))
    input_blob, input_buffer = make_blob(encrypted)
    output_blob = DataBlob()

    if not crypt32.CryptUnprotectData(
        ctypes.byref(input_blob),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(output_blob),
    ):
        raise ctypes.WinError()

    try:
        decrypted = ctypes.string_at(output_blob.pbData, output_blob.cbData)
        return decrypted.decode("utf-8")
    finally:
        kernel32.LocalFree(output_blob.pbData)
        _ = input_buffer


def configure_dpapi(crypt32, kernel32):
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(DataBlob),
        ctypes.wintypes.LPCWSTR,
        ctypes.POINTER(DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.wintypes.DWORD,
        ctypes.POINTER(DataBlob),
    ]
    crypt32.CryptProtectData.restype = ctypes.wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DataBlob),
        ctypes.c_void_p,
        ctypes.POINTER(DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.wintypes.DWORD,
        ctypes.POINTER(DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = ctypes.wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p


def main():
    server = ThreadingHTTPServer((HOST, PORT), MapsDataViewerHandler)
    if sys.stdout:
        print(f"Google Maps data viewer running at http://{HOST}:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        (Path(__file__).resolve().parent / "server.fatal.log").write_text(
            str(error),
            encoding="utf-8",
        )
        raise
