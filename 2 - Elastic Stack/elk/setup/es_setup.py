import base64
import json
import os
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ES = "http://elasticsearch:9200"
PASSWORD = os.environ["ELASTIC_PASSWORD"]
TOKEN = base64.b64encode(f"elastic:{PASSWORD}".encode()).decode()


def request(method, url, data=None, content_type="application/json"):
    if isinstance(data, dict):
        data = json.dumps(data).encode()
    headers = {"Authorization": f"Basic {TOKEN}", "Content-Type": content_type, "kbn-xsrf": "true"}
    req = Request(url, data=data, headers=headers, method=method)
    for attempt in range(30):
        try:
            with urlopen(req, timeout=120) as response:
                return json.load(response)
        except HTTPError as error:
            if method == "GET" and error.code == 404:
                return None
            # Bezpečnostní API může být krátce nedostupné i po startu uzlu.
            if error.code != 503 or attempt == 29:
                raise
            time.sleep(2)


def setup_users():
    # Účet vytváříme jako poslední, jeho existence značí dokončené nastavení.
    if request("GET", f"{ES}/_security/user/logstash_internal"):
        print("Účty jsou připravené.")
        return

    request("POST", f"{ES}/_security/user/elastic/_password", {"password": PASSWORD})
    request("POST", f"{ES}/_security/user/kibana_system/_password", {"password": os.environ["KIBANA_PASSWORD"]})
    request("PUT", f"{ES}/_security/role/logstash_writer", {
        "cluster": ["monitor", "manage_index_templates"],
        "indices": [{
            "names": ["flights", "airports", "airlines"],
            "privileges": ["create_index", "index", "view_index_metadata"],
        }],
    })
    request("PUT", f"{ES}/_security/user/logstash_internal", {
        "password": os.environ["LOGSTASH_PASSWORD"],
        "roles": ["logstash_writer"],
    })
    print("Hesla, role a účet Logstashe jsou nastavené.")


if __name__ == "__main__":
    setup_users()
