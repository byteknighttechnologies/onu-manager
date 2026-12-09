import os
import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import threading
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
from .base import BaseONUDriver

GLOBAL_DEVICE_CACHE = {}
CACHED_UISP_TOKEN = None
CACHED_UISP_TOKEN_TS = 0.0
LOCK = threading.Lock()

class UbiquitiUFiberDriver(BaseONUDriver):
    def __init__(self, uisp_url: str = None, api_token: str = None):
        self.base_url = (uisp_url or os.getenv("UISP_API_URL", "")).rstrip("/")
        self.session = requests.Session()
        
        retries = Retry(total=2, backoff_factor=0.5, status_forcelist=[502, 503, 504])
        adapter = HTTPAdapter(pool_connections=50, pool_maxsize=50, max_retries=retries)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

        self.auth_token = api_token or os.getenv("UISP_API_TOKEN") or os.getenv("UISP_TOKEN") or (CACHED_UISP_TOKEN if (time.time() - CACHED_UISP_TOKEN_TS < 3600) else None)
        if self.auth_token:
            self.session.headers.update({"x-auth-token": self.auth_token})

    def _clean_str(self, val: str) -> str:
        return "".join(c for c in str(val).lower() if c.isalnum()) if val else ""

    def safe_float(self, val) -> float:
        if val is None:
            return 0.0
        try:
            return float(val)
        except (ValueError, TypeError):
            return 0.0

    def authenticate(self, username: str = None, password: str = None) -> bool:
        if self.auth_token and "x-auth-token" in self.session.headers:
            try:
                r = self.session.get(f"{self.base_url}/users/me", verify=False, timeout=8)
                if r.status_code == 200:
                    return True
            except Exception:
                pass

        user = username or os.getenv("UISP_USERNAME")
        pwd = password or os.getenv("UISP_PASSWORD")
        if not user or not pwd:
            print("[UISP Session Error] Missing credentials.")
            return False

        try:
            payload = {"username": user, "password": pwd}
            r = self.session.post(f"{self.base_url}/user/login", json=payload, verify=False, timeout=10)
            if r.status_code == 200:
                self.auth_token = r.headers.get("x-auth-token")
                if self.auth_token:
                    global CACHED_UISP_TOKEN, CACHED_UISP_TOKEN_TS
                    CACHED_UISP_TOKEN = self.auth_token
                    CACHED_UISP_TOKEN_TS = time.time()
                    self.session.headers.update({"x-auth-token": self.auth_token})
                    print("[UISP Session] Dynamic login successful (cached)!")
                    return True
            print(f"[UISP Session Error] HTTP {r.status_code}")
            return False
        except Exception as e:
            print(f"[UISP Session Exception] {e}")
            return False

    def get_sites(self) -> list:
        if not self.auth_token:
            self.authenticate()
        try:
            resp = self.session.get(f"{self.base_url}/sites", verify=False, timeout=8)
            if resp.status_code == 200:
                sites_raw = resp.json()
                formatted = []
                for s in sites_raw:
                    ident = s.get("identification") or {}
                    site_id = ident.get("id") or s.get("id")
                    site_name = ident.get("name") or s.get("name") or site_id
                    if site_id:
                        formatted.append({"id": site_id, "name": site_name})
                return formatted
            print(f"[UISP Sites Error] GET /sites returned HTTP {resp.status_code}")
            return []
        except Exception as e:
            print(f"[UISP Sites Exception] {e}")
            return []

    def refresh_cache_now(self):
        global GLOBAL_DEVICE_CACHE
        if not self.auth_token and not self.authenticate():
            return
        try:
            print("[UISP Cache] Fetching full device registry...")
            resp = self.session.get(f"{self.base_url}/devices", verify=False, timeout=20)
            if resp.status_code in (401, 403) and self.authenticate():
                resp = self.session.get(f"{self.base_url}/devices", verify=False, timeout=20)
            if resp.status_code == 200:
                devices = resp.json()
                new_cache = {}
                for dev in devices:
                    ident = dev.get("identification") or {}
                    dev_id = ident.get("id")
                    sn_raw = str(ident.get("serialNumber") or "")
                    mac_raw = str(ident.get("mac") or "")
                    
                    sn_clean = self._clean_str(sn_raw)
                    mac_clean = self._clean_str(mac_raw)
                    id_clean = self._clean_str(dev_id)
                    
                    if dev_id:
                        new_cache[dev_id] = dev
                    if id_clean:
                        new_cache[id_clean] = dev
                    if sn_raw:
                        new_cache[sn_raw] = dev
                        new_cache[sn_raw.upper()] = dev
                        new_cache[sn_raw.lower()] = dev
                    if sn_clean:
                        new_cache[sn_clean] = dev
                        if sn_clean.startswith("ubnt"):
                            new_cache[sn_clean[4:]] = dev
                    if mac_raw:
                        new_cache[mac_raw] = dev
                        new_cache[mac_raw.upper()] = dev
                        new_cache[mac_raw.lower()] = dev
                    if mac_clean:
                        new_cache[mac_clean] = dev

                with LOCK:
                    GLOBAL_DEVICE_CACHE = new_cache
                print(f"[UISP Cache] Success! Cached {len(devices)} devices across {len(new_cache)} keys.")
        except Exception as e:
            print(f"[UISP Cache Exception] {e}")

    def get_raw_dev(self, device_id: str) -> tuple:
        device_clean_id = str(device_id).strip().strip(".")
        target_clean = self._clean_str(device_clean_id)
        target_upper = device_clean_id.upper()
        target_lower = device_clean_id.lower()

        with LOCK:
            for key in (device_clean_id, target_upper, target_lower, target_clean):
                if key in GLOBAL_DEVICE_CACHE:
                    dev_data = GLOBAL_DEVICE_CACHE[key]
                    ident = dev_data.get("identification") or {}
                    return dev_data, ident.get("id")

            for k, v in GLOBAL_DEVICE_CACHE.items():
                if target_clean and (target_clean in k or k in target_clean):
                    ident = v.get("identification") or {}
                    return v, ident.get("id")

        self.refresh_cache_now()
        with LOCK:
            for key in (device_clean_id, target_upper, target_lower, target_clean):
                if key in GLOBAL_DEVICE_CACHE:
                    dev_data = GLOBAL_DEVICE_CACHE[key]
                    ident = dev_data.get("identification") or {}
                    return dev_data, ident.get("id")

        return None, None

    def resolve_parent_site(self, device_id: str) -> str:
        dev, target_uuid = self.get_raw_dev(device_id)

        if dev:
            attributes = dev.get("attributes") or {}
            ident = dev.get("identification") or {}
            parent_id = attributes.get("parentId") or ident.get("parentId")
            
            if parent_id:
                parent_dev, _ = self.get_raw_dev(parent_id)
                if not parent_dev and self.auth_token:
                    try:
                        r_olt = self.session.get(f"{self.base_url}/devices/{parent_id}", verify=False, timeout=8)
                        if r_olt.status_code == 200:
                            parent_dev = r_olt.json()
                    except Exception:
                        pass

                if parent_dev:
                    p_ident = parent_dev.get("identification") or {}
                    p_site = p_ident.get("site") or parent_dev.get("site") or {}
                    if isinstance(p_site, dict) and p_site.get("id"):
                        return p_site.get("id")

            site_info = ident.get("site") or {}
            if isinstance(site_info, dict) and site_info.get("id"):
                return site_info.get("id")

        return None

    def get_device_status(self, device_id: str) -> dict:
        dev_data, target_uuid = self.get_raw_dev(device_id)

        if dev_data:
            ident = dev_data.get("identification") or {}
            overview = dev_data.get("overview") or {}
            onu_block = dev_data.get("onu") or {}
            
            raw_sig = overview.get("signal")
            exp_score = overview.get("outageScore")
            if exp_score is None:
                exp_score = onu_block.get("experience", 100)
                
            authorized = ident.get("authorized", True)
            
            status_raw = str(overview.get("status", "")).lower()
            if not authorized or status_raw in ["adopting", "discovered", "pending", "unauthorized"]:
                status_str = "adopting"
            else:
                status_str = status_raw
                
            site_data = ident.get("site") or {}
            current_site_id = site_data.get("id") if isinstance(site_data, dict) else None
            site_name = site_data.get("name") if isinstance(site_data, dict) else "Unassigned"

            parent_site_id = self.resolve_parent_site(device_id)
            site_mismatch = bool(parent_site_id and current_site_id and parent_site_id != current_site_id)

            fw_version = ident.get("firmwareVersion") or "4.9.1"

            return {
                "vendor": "Ubiquiti",
                "id": target_uuid or device_id,
                "sn": ident.get("serialNumber", device_id),
                "status": status_str,
                "authorized": authorized,
                "site_name": str(site_name or "Unassigned").strip(),
                "site_mismatch": site_mismatch,
                "rx_power_dbm": self.safe_float(raw_sig),
                "experience_score": int(exp_score) if exp_score is not None else 100,
                "model": ident.get("modelName") or ident.get("model") or "UFiber ONU",
                "firmwareVersion": fw_version
            }

        return {
            "vendor": "Ubiquiti",
            "id": device_id,
            "sn": device_id,
            "status": "offline",
            "authorized": False,
            "site_name": "N/A",
            "site_mismatch": False,
            "rx_power_dbm": 0.0,
            "experience_score": 0,
            "model": "UFiber ONU",
            "firmwareVersion": "4.9.1"
        }

    def get_device_network_config(self, device_id: str) -> dict:
        dev_data, uisp_id = self.get_raw_dev(device_id)
        target_uuid = uisp_id or device_id

        if not self.auth_token:
            self.authenticate()

        endpoint = f"{self.base_url}/devices/onus/{target_uuid}/network"
        try:
            r = self.session.get(endpoint, verify=False, timeout=5)
            if r.status_code == 200:
                net_obj = r.json()
                mode = str(net_obj.get("mode", "bridge")).lower()
                wan_vlan = net_obj.get("wanVlan")
                ipv4_wan = (net_obj.get("ipv4") or {}).get("wan") or {}
                
                return {
                    "mode": mode,
                    "wanVlan": wan_vlan,
                    "wanMode": ipv4_wan.get("wanMode", "dhcp"),
                    "pppoeUser": ipv4_wan.get("pppoeUser", ""),
                    "isIpv6Enabled": net_obj.get("isIpv6Enabled", False),
                    "raw": net_obj
                }
        except Exception as e:
            print(f"[UISP Network API Exception] {e}")

        if dev_data and isinstance(dev_data, dict):
            attributes = dev_data.get("attributes") or {}
            onu_block = dev_data.get("onu") or {}
            cached_mode = dev_data.get("mode") or attributes.get("mode") or onu_block.get("mode")
            if cached_mode:
                return {
                    "mode": str(cached_mode).lower(),
                    "wanVlan": dev_data.get("wanVlan") or attributes.get("wanVlan") or onu_block.get("wanVlan"),
                    "wanMode": "dhcp",
                    "pppoeUser": "",
                    "isIpv6Enabled": dev_data.get("isIpv6Enabled", False),
                    "raw": dev_data
                }

        return {"mode": "bridge", "wanVlan": None, "wanMode": "dhcp", "pppoeUser": "", "isIpv6Enabled": False}

    def set_wan_config(self, device_id: str, wan_mode: str = "dhcp", pppoe_user: str = None, pppoe_password: str = None, enable_ipv6: bool = False, ipv6_mode: str = None) -> dict:
        dev_data, uisp_id = self.get_raw_dev(device_id)
        target_uuid = uisp_id or device_id
        if not self.auth_token:
            self.authenticate()

        endpoint = f"{self.base_url}/devices/onus/{target_uuid}/network"

        try:
            r_get = self.session.get(endpoint, verify=False, timeout=8)
            if r_get.status_code != 200:
                return {"success": False, "error": f"Failed to fetch network config (HTTP {r_get.status_code})"}

            net_obj = r_get.json()

            for invalid_key in ["router", "wifi", "overview", "identification"]:
                net_obj.pop(invalid_key, None)

            clean_wan_mode = str(wan_mode).lower().strip()

            net_obj["isIpv6Enabled"] = bool(enable_ipv6)

            if "ipv4" not in net_obj or not isinstance(net_obj["ipv4"], dict):
                net_obj["ipv4"] = {}
            if "wan" not in net_obj["ipv4"] or not isinstance(net_obj["ipv4"]["wan"], dict):
                net_obj["ipv4"]["wan"] = {}

            net_obj["ipv4"]["wan"]["wanMode"] = clean_wan_mode

            if clean_wan_mode == "pppoe":
                if pppoe_user is not None:
                    net_obj["ipv4"]["wan"]["pppoeUser"] = str(pppoe_user).strip()
                if pppoe_password is not None:
                    net_obj["ipv4"]["wan"]["pppoePassword"] = str(pppoe_password).strip()
                net_obj["ipv4"]["wan"]["pppoeMode"] = "auto"

            if "ipv6" not in net_obj or not isinstance(net_obj["ipv6"], dict):
                net_obj["ipv6"] = {}
            if isinstance(net_obj["ipv6"], dict) and "wan" in net_obj["ipv6"]:
                if isinstance(net_obj["ipv6"]["wan"], dict):
                    net_obj["ipv6"]["wan"].pop("wanMode", None)

            r_put = self.session.put(endpoint, json=net_obj, verify=False, timeout=25)
            if r_put.status_code in (200, 202, 204):
                self.refresh_cache_now()
                return {
                    "success": True,
                    "wanMode": clean_wan_mode,
                    "isIpv6Enabled": bool(enable_ipv6),
                    "message": f"Successfully updated WAN configuration (IPv4: {clean_wan_mode.upper()} | IPv6: {'ENABLED' if enable_ipv6 else 'DISABLED'})"
                }

            return {"success": False, "error": f"UISP API rejected PUT with HTTP {r_put.status_code}: {r_put.text}"}

        except Exception as e:
            return {"success": False, "error": str(e)}

    def set_wan_vlan(self, device_id: str, wan_vlan: int) -> dict:
        return self.update_network_mode_and_vlan(device_id, mode=None, wan_vlan=wan_vlan)

    def set_vlan(self, device_id: str, untagged_vlan: int = None, tagged_vlans: list = None, port: int = 1, mode: str = "access") -> bool:
        dev_data, uisp_id = self.get_raw_dev(device_id)
        target_uuid = uisp_id or device_id
        if not self.auth_token:
            self.authenticate()

        port_str = str(port)
        pvid = int(untagged_vlan) if untagged_vlan else 1
        tagged_list = [int(v) for v in tagged_vlans if str(v).isdigit()] if tagged_vlans else []

        endpoint_net = f"{self.base_url}/devices/onus/{target_uuid}/network"

        try:
            r_get = self.session.get(endpoint_net, verify=False, timeout=8)
            if r_get.status_code == 200:
                net_obj = r_get.json()
                for invalid_key in ["router", "wifi", "overview", "identification"]:
                    net_obj.pop(invalid_key, None)
                
                if "vlans" in net_obj and isinstance(net_obj["vlans"], list):
                    found = False
                    for v_item in net_obj["vlans"]:
                        if str(v_item.get("port")) == port_str:
                            v_item["nativeVlan"] = pvid
                            v_item["includeVlans"] = tagged_list
                            found = True
                            print(f"[UISP VLAN Mutate] Updated port {port_str}: nativeVlan={pvid}, includeVlans={tagged_list}")
                            break

                    if not found:
                        net_obj["vlans"].append({
                            "port": port_str,
                            "nativeVlan": pvid,
                            "includeVlans": tagged_list
                        })

                r_put = self.session.put(endpoint_net, json=net_obj, verify=False, timeout=25)
                if r_put.status_code in (200, 202, 204):
                    print(f"[UISP ONU VLAN Success] Successfully updated VLANs on LAN port {port_str} via {endpoint_net}")
                    return True
                print(f"[UISP ONU VLAN Error] PUT {endpoint_net} returned HTTP {r_put.status_code}: {r_put.text}")
        except Exception as e:
            print(f"[UISP ONU VLAN Exception] {e}")

        return False

    def update_network_mode_and_vlan(self, device_id: str, mode: str = None, wan_vlan: int = None) -> dict:
        dev_data, uisp_id = self.get_raw_dev(device_id)
        target_uuid = uisp_id or device_id
        if not self.auth_token:
            self.authenticate()

        endpoint = f"{self.base_url}/devices/onus/{target_uuid}/network"

        try:
            r_get = self.session.get(endpoint, verify=False, timeout=8)
            if r_get.status_code != 200:
                return {"success": False, "error": f"Failed to fetch network config (HTTP {r_get.status_code})"}

            net_obj = r_get.json()
            for invalid_key in ["router", "wifi", "overview", "identification"]:
                net_obj.pop(invalid_key, None)

            if mode:
                clean_m = mode.lower().strip()
                target_mode = "router" if clean_m in ["routed", "router"] else "bridge"
            else:
                target_mode = str(net_obj.get("mode", "bridge")).lower()

            if wan_vlan is not None and target_mode != "router":
                return {
                    "success": False,
                    "error": "WAN VLAN can only be updated when the device is in Router mode."
                }

            if target_mode == "router":
                net_obj["mode"] = "router"
                net_obj["lanProvisioned"] = True
                if wan_vlan is not None:
                    net_obj["wanVlan"] = int(wan_vlan)
            elif target_mode == "bridge":
                net_obj["mode"] = "bridge"
                net_obj["natFtp"] = False
                net_obj["natSip"] = False
                net_obj["upnpEnabled"] = False

            r_put = self.session.put(endpoint, json=net_obj, verify=False, timeout=25)
            if r_put.status_code in (200, 202, 204):
                self.refresh_cache_now()
                return {
                    "success": True,
                    "mode": target_mode,
                    "wan_vlan": net_obj.get("wanVlan"),
                    "message": f"Successfully updated device network config (Mode: {target_mode.upper()}, WAN VLAN: {net_obj.get('wanVlan')})"
                }

            return {"success": False, "error": f"UISP API rejected PUT with HTTP {r_put.status_code}: {r_put.text}"}

        except Exception as e:
            return {"success": False, "error": str(e)}

    def authorize_onu(self, device_id: str, site_id: str = "auto") -> bool:
        dev, uisp_id = self.get_raw_dev(device_id)
        target_uuid = uisp_id or device_id
        if not self.auth_token:
            self.authenticate()

        target_site = site_id
        if not target_site or target_site == "auto":
            target_site = self.resolve_parent_site(device_id)

        if not target_site:
            print(f"[UISP Action Error] Could not resolve target site_id for ONU {device_id}.")
            return False

        try:
            print(f"[UISP Action] Assigning Site for ONU {target_uuid} to Site {target_site}...")
            
            r_patch = self.session.patch(f"{self.base_url}/devices/{target_uuid}", json={"siteId": target_site}, verify=False, timeout=15)
            if r_patch.status_code in (200, 201, 202, 204):
                self.refresh_cache_now()
                return True

            r_auth = self.session.post(f"{self.base_url}/devices/{target_uuid}/authorize", json={"siteId": target_site}, verify=False, timeout=15)
            if r_auth.status_code in (200, 201, 202, 204):
                self.refresh_cache_now()
                return True

            r_gpon = self.session.put(f"{self.base_url}/devices/gpon/onus/{target_uuid}", json={"siteId": target_site}, verify=False, timeout=15)
            if r_gpon.status_code in (200, 201, 202, 204):
                self.refresh_cache_now()
                return True

            print(f"[UISP Action Error] All endpoints failed for {target_uuid}. HTTP {r_patch.status_code} / {r_auth.status_code} / {r_gpon.status_code}")
            return False
        except Exception as e:
            print(f"[UISP Action Exception] authorize_onu: {e}")
            return False

    def get_unassigned_onus(self) -> list:
        if not self.auth_token:
            self.authenticate()

        raw_unassigned = []
        try:
            r = self.session.get(f"{self.base_url}/devices/discovered", verify=False, timeout=10)
            if r.status_code == 200:
                discovered = r.json()
                if isinstance(discovered, list):
                    for dev in discovered:
                        ident = dev.get("identification") or {}
                        dev_id = ident.get("id") or dev.get("id")
                        sn = ident.get("serialNumber") or dev.get("serialNumber") or dev_id
                        model = ident.get("modelName") or ident.get("model") or "UFiber ONU"
                        if dev_id:
                            raw_unassigned.append({
                                "id": dev_id,
                                "sn": sn,
                                "model": model
                            })
        except Exception as e:
            print(f"[UISP Discovery Error] {e}")

        unassigned = []
        for item in raw_unassigned:
            parent_site = self.resolve_parent_site(item["id"])
            item["parent_site_id"] = parent_site
            unassigned.append(item)

        return unassigned

    def bulk_authorize_unassigned(self) -> dict:
        unassigned_onus = self.get_unassigned_onus()
        results = {"success_count": 0, "failed_count": 0, "details": []}

        for item in unassigned_onus:
            dev_id = item["id"]
            sn = item["sn"]
            parent_site = item["parent_site_id"]

            if parent_site:
                success = self.authorize_onu(dev_id, site_id=parent_site)
                if success:
                    results["success_count"] += 1
                    results["details"].append({"sn": sn, "status": "AUTHORIZED", "site_id": parent_site})
                else:
                    results["failed_count"] += 1
                    results["details"].append({"sn": sn, "status": "FAILED", "reason": "UISP API rejection"})
            else:
                results["failed_count"] += 1
                results["details"].append({"sn": sn, "status": "SKIPPED", "reason": "Could not resolve parent OLT site"})

        return results

    def set_device_mode(self, device_id: str, mode: str) -> bool:
        return self.update_network_mode_and_vlan(device_id, mode=mode).get("success", False)

    def set_mode(self, device_id: str, mode: str) -> bool:
        return self.set_device_mode(device_id, mode)

    def reboot_device(self, device_id: str) -> bool:
        dev, uisp_id = self.get_raw_dev(device_id)
        target_uuid = uisp_id or device_id
        try:
            r = self.session.post(f"{self.base_url}/devices/{target_uuid}/restart", json={}, verify=False, timeout=15)
            return r.status_code in (200, 202, 204)
        except Exception:
            return False
