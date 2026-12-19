import time
from pathlib import Path

from es_setup import ES, request

KIBANA = "http://kibana:5601/api"


def wait_for_data():
    expected = {"flights": 40000, "airports": 322, "airlines": 14}
    for _ in range(120):
        counts = {}
        for index in expected:
            result = request("GET", f"{ES}/{index}/_count")
            counts[index] = result["count"] if result else 0
        print("Počty dokumentů:", counts)
        if counts == expected:
            return
        time.sleep(3)
    raise SystemExit(f"Neúplný import: {counts}, očekáváno {expected}")


def import_dashboard():
    if request("GET", f"{KIBANA}/saved_objects/dashboard/dashboard-letecka-doprava"):
        print("Dashboard již existuje, zachovávám uložené změny.")
        return

    # Kibana přijímá export jako soubor formuláře multipart/form-data.
    export = Path("/results/dashboard.ndjson").read_bytes()
    body = (
        b'--KibanaExport\r\n'
        b'Content-Disposition: form-data; name="file"; filename="dashboard.ndjson"\r\n'
        b'Content-Type: application/ndjson\r\n\r\n'
        + export + b'\r\n--KibanaExport--\r\n'
    )
    result = request("POST", f"{KIBANA}/saved_objects/_import?overwrite=true",
                     body, "multipart/form-data; boundary=KibanaExport")
    if not result["success"] or result["successCount"] != 10:
        raise SystemExit(f"Import dashboardu selhal: {result}")
    print("Importováno 10 objektů.")


if __name__ == "__main__":
    wait_for_data()
    import_dashboard()
    # Pohled flights je součástí exportu, doplníme jen oba číselníky.
    for index in ("airports", "airlines"):
        if not request("GET", f"{KIBANA}/data_views/data_view/{index}"):
            request("POST", f"{KIBANA}/data_views/data_view", {
                "data_view": {"id": index, "name": index, "title": index},
            })
