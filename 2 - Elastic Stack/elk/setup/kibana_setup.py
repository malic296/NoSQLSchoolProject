import base64
import json
import logging
import time
import urllib.error
import urllib.request
import uuid
from es_setup import ELASTIC_PASSWORD, request

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s")
log = logging.getLogger("kibana-setup")

KIBANA_URL = "http://kibana:5601"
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


def wait_for_data():
    expected = {"flights": 40000, "airports": 322, "airlines": 14}
    for _ in range(120):
        counts = {}
        for index in expected:
            try:
                counts[index] = request("GET", f"/{index}/_count")["count"]
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise
        log.info("Počty dokumentů: %s", counts)
        if counts == expected:
            return
        time.sleep(3)
    raise SystemExit(f"Neúplný import: {counts}, očekáváno {expected}")


def import_saved_objects():
    try:
        call("GET", "/api/saved_objects/dashboard/dashboard-letecka-doprava")
        log.info("Dashboard již existuje, zachovávám uložené změny.")
        return
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise

    boundary = uuid.uuid4().hex
    with open(f"{RESULTS_DIR}/dashboard.ndjson", "rb") as handle:
        body = b"".join([
            f"--{boundary}\r\n".encode(),
            b'Content-Disposition: form-data; name="file"; filename="dashboard.ndjson"\r\n',
            b"Content-Type: application/ndjson\r\n\r\n",
            handle.read(),
            f"\r\n--{boundary}--\r\n".encode(),
        ])
    result = call(
        "POST",
        "/api/saved_objects/_import?overwrite=true",
        body=body,
        content_type=f"multipart/form-data; boundary={boundary}",
    )
    if not result.get("success") or result.get("successCount", 0) < 10:
        raise SystemExit(f"Import dashboardu selhal: {result.get('errors', result)}")
    log.info("Importováno %s objektů", result["successCount"])


if __name__ == "__main__":
    wait_for_kibana()
    wait_for_data()
    create_data_views()
    import_saved_objects()
    log.info("nastaveni kibany dokonceno")
