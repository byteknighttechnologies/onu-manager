import os
import json
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from app.drivers.ufiber import UbiquitiUFiberDriver, GLOBAL_DEVICE_CACHE, LOCK

app = FastAPI(title="UFiber ONU Manager API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = os.path.dirname(__file__)
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")

if os.path.exists(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/")
def serve_gui():
    index_file = os.path.join(TEMPLATES_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    raise HTTPException(status_code=404, detail="index.html not found in app/templates")

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.get("/api/sites")
def get_sites():
    driver = UbiquitiUFiberDriver()
    return driver.get_sites()

@app.get("/api/olts")
def get_olts():
    driver = UbiquitiUFiberDriver()
    if not driver.auth_token:
        driver.authenticate()

    olts = []
    raw_olts = []
    
    try:
        r = driver.session.get(f"{driver.base_url}/devices?type=olt", verify=False, timeout=15)
        if r.status_code == 200:
            raw_olts = r.json()
    except Exception as e:
        print(f"[UISP OLT Fetch Exception] {e}")

    if not raw_olts:
        if not GLOBAL_DEVICE_CACHE:
            driver.refresh_cache_now()
        with LOCK:
            unique_devices = {id(v): v for v in GLOBAL_DEVICE_CACHE.values() if isinstance(v, dict)}.values()
            for dev in unique_devices:
                ident = dev.get("identification") or {}
                category = str(ident.get("category") or "").lower()
                type_str = str(ident.get("type") or "").lower()
                model = str(ident.get("model") or ident.get("modelName") or "").lower()
                
                if (category in ["optical", "olt"] or type_str == "olt" or "olt" in model) and not ("onu" in type_str or "nano" in model or "loco" in model or "wifi6" in model):
                    raw_olts.append(dev)

    seen_ids = set()
    for dev in raw_olts:
        ident = dev.get("identification") or {}
        dev_id = ident.get("id") or dev.get("id")
        if dev_id and dev_id not in seen_ids:
            seen_ids.add(dev_id)
            overview = dev.get("overview") or {}
            site_data = ident.get("site") or dev.get("site") or {}
            ip_info = dev.get("ipAddress") or ident.get("ipAddress") or overview.get("ipAddress") or "N/A"
            
            olts.append({
                "id": dev_id,
                "name": ident.get("name") or ident.get("hostname") or "UFiber OLT",
                "model": ident.get("modelName") or ident.get("model") or "UFiber OLT",
                "site_name": site_data.get("name") if isinstance(site_data, dict) else "Unassigned",
                "status": str(overview.get("status") or "offline").lower(),
                "ip": ip_info
            })

    return olts

@app.get("/api/devices/unassigned")
def get_unassigned_onus():
    driver = UbiquitiUFiberDriver()
    return driver.get_unassigned_onus()

@app.post("/api/devices/bulk-authorize")
def bulk_authorize_onus():
    driver = UbiquitiUFiberDriver()
    return driver.bulk_authorize_unassigned()

@app.get("/api/device/ubiquiti/{device_id}")
def get_device_details(device_id: str):
    driver = UbiquitiUFiberDriver()
    status = driver.get_device_status(device_id)
    if not status or (status.get("status") == "offline" and not status.get("authorized")):
        raise HTTPException(status_code=404, detail="Device not found or offline.")
    return status

@app.get("/api/device/ubiquiti/{device_id}/network")
def get_device_network_config(device_id: str):
    driver = UbiquitiUFiberDriver()
    cfg = driver.get_device_network_config(device_id)
    if not cfg:
        raise HTTPException(status_code=404, detail="Network configuration not found.")
    return cfg

@app.get("/api/device/ubiquiti/{device_id}/wifi")
def get_device_wifi(device_id: str):
    return {"has_wifi": True, "active_interfaces": ["wlan0"], "status": "ACTIVE"}

@app.post("/api/device/ubiquiti/{device_id}/authorize")
def authorize_device(device_id: str, payload: dict = None):
    site_id = (payload or {}).get("site_id", "auto")
    driver = UbiquitiUFiberDriver()
    
    _, target_uuid = driver.get_raw_dev(device_id)
    if not target_uuid:
        driver.refresh_cache_now()
        _, target_uuid = driver.get_raw_dev(device_id)

    actual_id = target_uuid or device_id
    success = driver.authorize_onu(actual_id, site_id=site_id)
    if not success:
        raise HTTPException(status_code=404, detail="Site assignment failed: Could not bind device to target site in UISP.")
    return {"success": True, "message": "Successfully updated site assignment for device."}

@app.post("/api/device/ubiquiti/{device_id}/vlan")
def set_lan_vlan(device_id: str, payload: dict):
    untagged_vlan = payload.get("untagged_vlan")
    tagged_vlans = payload.get("tagged_vlans", [])
    port = payload.get("port", 1)
    mode = payload.get("mode", "access")

    driver = UbiquitiUFiberDriver()
    success = driver.set_vlan(
        device_id=device_id,
        untagged_vlan=untagged_vlan,
        tagged_vlans=tagged_vlans,
        port=port,
        mode=mode
    )

    if not success:
        raise HTTPException(status_code=500, detail="Failed to update LAN VLAN configuration.")

    return {
        "success": True,
        "message": f"VLANs updated on Port {port}: Untagged={untagged_vlan}, Tagged={tagged_vlans} (Mode: {mode})"
    }

@app.post("/api/device/ubiquiti/{device_id}/wan-vlan")
def set_wan_vlan(device_id: str, payload: dict):
    wan_vlan = payload.get("wan_vlan")
    if wan_vlan is None or not str(wan_vlan).isdigit():
        raise HTTPException(status_code=400, detail="Invalid or missing 'wan_vlan' parameter.")

    driver = UbiquitiUFiberDriver()
    res = driver.set_wan_vlan(device_id, int(wan_vlan))
    if not res.get("success"):
        raise HTTPException(status_code=500, detail=res.get("error", "Failed to update WAN VLAN."))
    return res

@app.post("/api/device/ubiquiti/{device_id}/wan")
def set_wan_config(device_id: str, payload: dict):
    wan_mode = payload.get("wan_mode", "dhcp")
    pppoe_user = payload.get("pppoe_user")
    pppoe_password = payload.get("pppoe_password")
    enable_ipv6 = payload.get("enable_ipv6", False)

    driver = UbiquitiUFiberDriver()
    res = driver.set_wan_config(
        device_id,
        wan_mode=wan_mode,
        pppoe_user=pppoe_user,
        pppoe_password=pppoe_password,
        enable_ipv6=enable_ipv6
    )
    if not res.get("success"):
        raise HTTPException(status_code=500, detail=res.get("error", "Failed to update WAN configuration."))
    return res

@app.post("/api/device/ubiquiti/{device_id}/mode")
@app.post("/api/device/ubiquiti/{device_id}/network-mode")
def set_network_mode(device_id: str, payload: dict):
    mode = payload.get("mode")
    wan_vlan = payload.get("wan_vlan")

    if mode:
        m_clean = mode.lower().strip()
        if m_clean in ["routed", "router"]:
            target_mode = "router"
        elif m_clean == "bridge":
            target_mode = "bridge"
        else:
            raise HTTPException(status_code=400, detail="Mode must be 'bridge' or 'router'.")
    else:
        target_mode = None

    driver = UbiquitiUFiberDriver()
    res = driver.update_network_mode_and_vlan(device_id, mode=target_mode, wan_vlan=wan_vlan)
    if not res.get("success"):
        raise HTTPException(status_code=500, detail=res.get("error", "Failed to update network settings."))
    return res

@app.post("/api/device/ubiquiti/{device_id}/reboot")
def reboot_device(device_id: str):
    driver = UbiquitiUFiberDriver()
    success = driver.reboot_device(device_id)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to initiate device reboot.")
    return {"success": True, "message": "Reboot command dispatched successfully."}

# --- Calix APIRouter Registration ---
from app.calix_routes import router as calix_router
app.include_router(calix_router)

# --- Calix APIRouter Registration ---
from app.calix_routes import router as calix_router
app.include_router(calix_router)
