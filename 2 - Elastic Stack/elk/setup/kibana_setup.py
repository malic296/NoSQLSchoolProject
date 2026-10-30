import base64
import glob
import json
import logging
import os
import time
import urllib.error
import urllib.request
import uuid

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s")
log = logging.getLogger("kibana-setup")

KIBANA_URL = "http://kibana:5601"
ELASTIC_PASSWORD = os.environ["ELASTIC_PASSWORD"]
RESULTS_DIR = "/results"

DATA_VIEWS = [
    {"id": "flights", "name": "flights", "title": "flights", "timeFieldName": "@timestamp"},
    {"id": "airports", "name": "airports", "title": "airports"},
    {"id": "airlines", "name": "airlines", "title": "airlines"},
]


def auth_header():
    token = base64.b64encode(f"elastic:{ELASTIC_PASSWORD}".encode()).decode()
    return f"Basic {token}"


def call(method, path, payload=None, body=None, content_type="application/json"):
    data = body if body is not None else (json.dumps(payload).encode() if payload is not None else None)
    req = urllib.request.Request(f"{KIBANA_URL}{path}", data=data, method=method)
    req.add_header("Authorization", auth_header())
    req.add_header("kbn-xsrf", "true")
    if data is not None:
        req.add_header("Content-Type", content_type)
    with urllib.request.urlopen(req, timeout=120) as response:
        text = response.read().decode()
        return json.loads(text) if text else {}


def wait_for_kibana():
    for attempt in range(1, 61):
        try:
            status = call("GET", "/api/status")
            if status.get("status", {}).get("overall", {}).get("level") == "available":
                log.info("kibana je dostupna")
                return
        except Exception as error:
            log.warning("cekam na kibanu (%s/60): %s", attempt, error)
        time.sleep(5)
    raise SystemExit("kibana nenabehla")


def create_data_views():
    for view in DATA_VIEWS:
        try:
            call("GET", f"/api/data_views/data_view/{view['id']}")
            log.info("data view %s uz existuje", view["id"])
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            call("POST", "/api/data_views/data_view", {"data_view": view, "override": False})
            log.info("data view %s vytvoren", view["id"])


def import_saved_objects():
    files = sorted(glob.glob(os.path.join(RESULTS_DIR, "*.ndjson")))
    if not files:
        log.warning("v %s neni zadny .ndjson soubor, import dashboardu preskocen", RESULTS_DIR)
        return

    for path in files:
        boundary = uuid.uuid4().hex
        with open(path, "rb") as handle:
            content = handle.read()
        body = b"".join([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="file"; filename="{os.path.basename(path)}"\r\n'.encode(),
            b"Content-Type: application/ndjson\r\n\r\n",
            content,
            f"\r\n--{boundary}--\r\n".encode(),
        ])
        result = call(
            "POST",
            "/api/saved_objects/_import?overwrite=true",
            body=body,
            content_type=f"multipart/form-data; boundary={boundary}",
        )
        log.info("import %s: uspesne %s objektu", os.path.basename(path), result.get("successCount"))
        for error in result.get("errors", []):
            log.error("chyba importu: %s", error)


if __name__ == "__main__":
    wait_for_kibana()
    create_data_views()
    import_saved_objects()
    log.info("nastaveni kibany dokonceno")
