import json
from urllib.request import urlopen


def read(port, path):
    with urlopen(f"http://127.0.0.1:{port}/{path}", timeout=10) as response:
        return json.load(response)


fleet = read(8000, "vehicles")
assert fleet == read(3000, "api/vehicles")
assert len(fleet) == len({v["id"] for v in fleet}) == 1000
assert all(0 <= v["battery"] <= 100 for v in fleet)
sample = read(8000, "vehicles/EV-0118")
assert sample in fleet
print(len(fleet), "vehicles verified", sample)
