import os
import time
import json
import requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

UISP_URL = os.getenv("UISP_API_URL", "").rstrip("/")
TOKEN = os.getenv("UISP_API_TOKEN") or os.getenv("UISP_TOKEN")
TARGET_UUID = "45fc5c4f-27c5-426c-8139-b1a21e9f5099"
PING_HOST = "1.1.1.1"

session = requests.Session()
if TOKEN:
    session.headers.update({"x-auth-token": TOKEN})

def test_remote_ping():
    print(f"=== Testing Top-Level UISP Tools Ping API ===")
    
    # Payload passing deviceId inside request body
    ping_url = f"{UISP_URL}/tools/ping"
    payload = {
        "deviceId": TARGET_UUID,
        "hostname": PING_HOST,
        "count": 4,
        "size": 64
    }
    
    print(f"\n[1] Sending POST {ping_url}...")
    try:
        r = session.post(ping_url, json=payload, verify=False, timeout=10)
        print(f"    HTTP Status: {r.status_code}")
        print(f"    Response Raw: {r.text}")
        if r.status_code not in (200, 201, 202):
            print(f"    ❌ Endpoint rejected payload.")
            return
            
        res_data = r.json()
        task_id = res_data.get("taskId") or res_data.get("id")
        
    except Exception as e:
        print(f"    ❌ Exception initiating ping: {e}")
        return

    if task_id:
        poll_url = f"{UISP_URL}/tools/ping/{task_id}"
        print(f"\n[2] Polling task results: GET {poll_url}...")
        
        for attempt in range(1, 6):
            time.sleep(2)
            r_poll = session.get(poll_url, verify=False, timeout=10)
            if r_poll.status_code == 200:
                poll_data = r_poll.json()
                status = poll_data.get("status") or poll_data.get("state")
                print(f"    Attempt {attempt}: Status = {status}")
                if status in ["completed", "done", "finished"]:
                    print("\n✓ Ping Task Completed Successfully!")
                    print("Results:", json.dumps(poll_data, indent=2))
                    return
            else:
                print(f"    Attempt {attempt}: HTTP {r_poll.status_code}")

if __name__ == "__main__":
    test_remote_ping()
