import json
import re
import sys
import time
from http.client import HTTPException
from urllib.parse import quote, urlencode

from client import Partner, contract, require, setting


def object_key():
    name = setting("DUAVIA_OBJECT")
    require(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,47}", name), "Invalid object key.")
    return name


def read(api):
    path = "/objects/" + object_key() + "?"
    query = {"limit": 100}
    while True:
        page, _ = api.request("GET", path + urlencode(query))
        require(isinstance(page["items"], list))
        for item in page["items"]:
            require(isinstance(item, dict))
            print(json.dumps(item, allow_nan=False, separators=(",", ":")))
        cursor = page["next_cursor"]
        if cursor is None:
            return
        require(isinstance(cursor, str) and cursor and cursor != query.get("cursor"))
        query["cursor"] = cursor


def change():
    args = json.load(sys.stdin)
    require(isinstance(args, dict) and args.keys() == {"external_id", "data", "expected"},
            "Supply one JSON document with external_id, data and expected.")
    value = args["external_id"]
    require(isinstance(value, str) and 1 <= len(value) <= 160 and value.isprintable()
            and value not in (".", ".."), "Invalid external_id.")
    for key in ("data", "expected"):
        require(isinstance(args[key], dict) and args[key], "Use nonempty data and expected objects.")
    return args


def review(api):
    request = {"name": object_key() + ".update", "arguments": change()}
    result, _ = api.request("POST", "/portal/sandbox", payload=request)
    if result["conflict"] is True:
        raise SystemExit("Conflict. Ask the record owner to review the prior values.")
    require(result["allowed"] is True and result["conflict"] is False,
            "Denied or invalid. Review the command and partner grants with the administrator.")
    print("Allowed by the simulator.")


def boundary(api):
    request = {"name": object_key() + ".list", "arguments": {}}
    result, _ = api.request("POST", "/portal/sandbox", payload=request)
    require(result["allowed"] is False and result["conflict"] is False and result["code"] == "denied",
            "Expected the restricted object to be denied. Review the connection grants.")
    print("List access denied by the simulator.")


def status_path(request_id):
    require(isinstance(request_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,96}", request_id),
            "Invalid request ID.")
    return "/requests/" + request_id


def poll(api, request_id, delay):
    path = status_path(request_id)
    deadline = time.monotonic() + 300
    while time.monotonic() + delay <= deadline:
        time.sleep(delay)
        result, headers = api.request("GET", path)
        require(result["request_id"] == request_id)
        state = result["status"]
        if state == "applied":
            print("Applied.")
            return
        if state in ("rejected", "conflict"):
            raise SystemExit("Update " + state + ". Review the request in Duavia.")
        require(state in ("pending", "processing"))
        delay = max(1, int(headers.get("Retry-After", delay or 3)))
    raise SystemExit("Still pending. Resume with the wait command.")


def update(api):
    key = setting("DUAVIA_IDEMPOTENCY_KEY")
    require(key.isascii() and key.isprintable() and key.strip() == key and "," not in key and len(key) <= 192,
            "Invalid idempotency key.")
    command = change()
    path = "/objects/" + object_key() + "/" + quote(command.pop("external_id"), safe="")
    result, headers = api.request("PATCH", path, key=key, payload=command)
    request_id = result["request_id"]
    require(headers["Location"] == "/api" + status_path(request_id))
    print("Request ID:", request_id)
    poll(api, request_id, max(1, int(headers["Retry-After"])))


def wait(api):
    poll(api, setting("DUAVIA_REQUEST_ID"), 0)


if __name__ == "__main__":
    actions = {action.__name__: action for action in (contract, read, review, boundary, update, wait)}
    require(len(sys.argv) == 2 and sys.argv[1] in actions, "Choose " + ", ".join(actions) + ".")
    try:
        actions[sys.argv[1]](Partner())
    except (HTTPException, OSError):
        sys.exit("Connection or I/O failure. Check the endpoint, certificate and network.")
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        sys.exit("Invalid input or API contract.")
