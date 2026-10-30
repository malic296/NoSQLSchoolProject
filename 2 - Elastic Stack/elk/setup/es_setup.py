import base64
import json
import logging
import os
import time
import urllib.error
import urllib.request

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s")
log = logging.getLogger("es-setup")

ES_URL = "http://elasticsearch:9200"
ELASTIC_PASSWORD = os.environ["ELASTIC_PASSWORD"]
KIBANA_PASSWORD = os.environ["KIBANA_PASSWORD"]
LOGSTASH_PASSWORD = os.environ["LOGSTASH_PASSWORD"]

OUR_INDICES = ["flights*", "airports*", "airlines*"]


def request(method, path, payload=None):
    token = base64.b64encode(f"elastic:{ELASTIC_PASSWORD}".encode()).decode()
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(f"{ES_URL}{path}", data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Basic {token}")
    with urllib.request.urlopen(req, timeout=30) as response:
        body = response.read().decode()
        return json.loads(body) if body else {}


def wait_for_elasticsearch():
    for attempt in range(1, 61):
        try:
            health = request("GET", "/_cluster/health")
            if health.get("status") in ("green", "yellow"):
                log.info("elasticsearch je dostupny, stav %s", health["status"])
                return
        except Exception as error:
            log.warning("cekam na elasticsearch (%s/60): %s", attempt, error)
        time.sleep(5)
    raise SystemExit("elasticsearch nenabehl")


def setup_users():
    request("POST", "/_security/user/kibana_system/_password", {"password": KIBANA_PASSWORD})
    log.info("heslo uzivatele kibana_system nastaveno")

    request("PUT", "/_security/role/logstash_writer", {
        "cluster": ["monitor", "manage_index_templates"],
        "indices": [{
            "names": OUR_INDICES,
            "privileges": ["create_index", "create", "index", "write", "view_index_metadata", "auto_configure"],
        }],
    })
    log.info("role logstash_writer omezena na indexy %s", ", ".join(OUR_INDICES))

    request("PUT", "/_security/user/logstash_internal", {
        "password": LOGSTASH_PASSWORD,
        "roles": ["logstash_writer"],
        "full_name": "Logstash zapisovaci ucet",
    })
    log.info("uzivatel logstash_internal pripraven")


if __name__ == "__main__":
    wait_for_elasticsearch()
    setup_users()
    log.info("nastaveni zabezpeceni dokonceno")
