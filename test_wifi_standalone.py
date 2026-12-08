import os
import requests
import json
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

UISP_URL = os.getenv("UISP_API_URL", "").rstrip("/")
TOKEN = os.getenv("UISP_API_TOKEN") or os.getenv("UISP_TOKEN")
TARGET_UUID = "45fc5c4f-27c5-426c-8139-b1a21e9f5099"

session = requests.Session()
if TOKEN:
    session.headers.update({"x-auth-token": TOKEN})

def test_put_config():
    print(f"=== Testing PUT Configuration API on UUID: {TARGET_UUID} ===")
    
    # 1. Fetch full device record to inspect 'configuration'
    dev_url = f"{UISP_URL}/devices/{TARGET_UUID}"
    r_dev = session.get(dev_url, verify=False, timeout=10)
    if r_dev.status_code != 200:
        print(f"Failed to fetch device GET {dev_url}. HTTP {r_dev.status_code}")
        return

    dev_obj = r_dev.json()
    config_obj = dev_obj.get("configuration") or {}
    print("\n[1] Current 'configuration' block from GET /devices/{uuid}:")
    print(json.dumps(config_obj, indent=2))

    # 2. Test PUT to /devices/onus/{uuid}
    onu_url = f"{UISP_URL}/devices/onus/{TARGET_UUID}"
    print(f"\n[2] Testing PUT {onu_url}...")
    r_onu = session.get(onu_url, verify=False, timeout=10)
    print(f"    GET /devices/onus/{{uuid}} Status: {r_onu.status_code}")
    if r_onu.status_code == 200:
        print("    Response from /devices/onus/{uuid}:")
        print(json.dumps(r_onu.json(), indent=2))

if __name__ == "__main__":
    test_put_config()
