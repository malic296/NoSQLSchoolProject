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

OUR_INDICES = ["flights", "airports", "airlines"]


def request(method, path, payload=None):
    token = base64.b64encode(f"elastic:{ELASTIC_PASSWORD}".encode()).decode()
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(f"{ES_URL}{path}", data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Basic {token}")
    for attempt in range(30):
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                body = response.read().decode()
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as error:
            if error.code != 503 or attempt == 29:
                raise
            log.info("Elasticsearch ještě nepřijímá požadavek %s", path)
            time.sleep(2)


def setup_users():
    try:
        if request("GET", "/_security/user/logstash_internal"):
            log.info("Účty jsou připravené.")
            return
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise

    request("POST", "/_security/user/elastic/_password", {"password": ELASTIC_PASSWORD})
    request("POST", "/_security/user/kibana_system/_password", {"password": os.environ["KIBANA_PASSWORD"]})
    log.info("heslo uzivatele kibana_system nastaveno")

    request("PUT", "/_security/role/logstash_writer", {
        "cluster": ["monitor", "manage_index_templates"],
        "indices": [{
            "names": OUR_INDICES,
            "privileges": ["create_index", "index", "view_index_metadata"],
        }],
    })
    log.info("role logstash_writer omezena na indexy %s", ", ".join(OUR_INDICES))

    request("PUT", "/_security/user/logstash_internal", {
        "password": os.environ["LOGSTASH_PASSWORD"],
        "roles": ["logstash_writer"],
        "full_name": "Logstash zapisovaci ucet",
    })
    log.info("uzivatel logstash_internal pripraven")


if __name__ == "__main__":
    setup_users()
    log.info("nastaveni zabezpeceni dokonceno")
