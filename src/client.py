import json
import os
from http.client import HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit


def require(condition, message="Unexpected API response."):
    if not condition:
        raise SystemExit(message)


def setting(name):
    value = os.getenv(name)
    require(value, "Set " + name + ".")
    return value


class Partner:
    def __init__(self):
        target = urlsplit(setting("DUAVIA_API_URL"))
        require(target.scheme == "https" and target.hostname and target.username is None
                and target.path.rstrip("/") == "/api" and not target.query and not target.fragment,
                "Set DUAVIA_API_URL to the HTTPS base URL ending in /api.")
        self.host, self.port = target.hostname, target.port
        self.token = Path("/run/secrets/token").read_text(encoding="utf-8").strip()
        require(self.token and self.token.isascii() and self.token.isprintable(), "Invalid DUAVIA_TOKEN.")

    def request(self, method, path, *, payload=None, key=None, anonymous=False):
        headers = {"Accept": "application/json"}
        if not anonymous:
            headers["Authorization"] = "Bearer " + self.token
        if key:
            headers["Idempotency-Key"] = key
        body = None
        if payload is not None:
            body = json.dumps(payload, allow_nan=False).encode()
            headers["Content-Type"] = "application/json"
        client = HTTPSConnection(self.host, self.port, timeout=30)
        try:
            client.request(method, "/api" + path, body=body, headers=headers)
            response = client.getresponse()
            if anonymous:
                require(response.status == 401, "Expected HTTP 401 without a credential.")
                return
            require(response.status == (202 if method == "PATCH" else 200),
                    f"API returned HTTP {response.status}.")
            require(response.headers.get_content_type() == "application/json")
            document = json.load(response)
            require(isinstance(document, dict))
            return document, response.headers
        finally:
            client.close()


def check_references(spec, value):
    if isinstance(value, dict):
        if "$ref" in value:
            pointer = value["$ref"]
            require(pointer.startswith("#/components/"), "Unexpected contract reference.")
            target = spec
            for name in pointer[2:].split("/"):
                target = target[name.replace("~1", "/").replace("~0", "~")]
            require(isinstance(target, dict))
        value = value.values()
    elif not isinstance(value, list):
        return
    for child in value:
        check_references(spec, child)


def contract(api):
    api.request("GET", "/openapi.json", anonymous=True)
    spec, _ = api.request("GET", "/openapi.json")
    require(spec["openapi"].startswith("3.1.") and spec["servers"][0]["url"] == "/api")
    auth = spec["components"]["securitySchemes"]["bearer"]
    require(auth["type"] == "http" and auth["scheme"] == "bearer" and spec["security"] == [{"bearer": []}])
    require(spec["paths"]["/openapi.json"]["get"]["operationId"] == "contract")
    operations = set()
    for path, methods in spec["paths"].items():
        require(path.startswith("/") and methods)
        for verb, operation in methods.items():
            name = operation["operationId"]
            require(name and name not in operations)
            operations.add(name)
            success = "200" if verb == "get" else "202"
            require(success in operation["responses"] and "401" in operation["responses"])
    check_references(spec, spec)
    print("Authentication and OpenAPI contract verified.")
