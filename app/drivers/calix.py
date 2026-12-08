import paramiko
import time
import re
import hashlib

class CalixLegacyDriver:
    def __init__(self, host, username, password, port=22, prompt=r'[\w\-]+>'):
        self.host = host
        self.username = username
        self.password = password
        self.port = port
        self.prompt_pattern = re.compile(r'[\w\-]+[>#]\s*$')
        self.client = None
        self.shell = None

    def connect(self):
        self.client = paramiko.SSHClient()
        self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        self.client.connect(
            hostname=self.host,
            port=self.port,
            username=self.username,
            password=self.password,
            look_for_keys=False,
            allow_agent=False,
            timeout=15
        )
        self.shell = self.client.invoke_shell(width=512, height=10000)
        time.sleep(0.8)

        if self.shell.recv_ready():
            self.shell.recv(65535)

        for cmd in [
            "set session pager disabled",
            "set session alarm-notif disabled",
            "set session event-notif disabled",
            "set session tca-notif disabled"
        ]:
            self.shell.send(cmd + "\n")
            time.sleep(0.15)
            if self.shell.recv_ready():
                self.shell.recv(65535)

    def send_command(self, cmd, wait_time=0.4, max_timeout=15):
        if not self.shell or not self.shell.get_transport() or not self.shell.get_transport().is_active():
            self.connect()

        while self.shell.recv_ready():
            self.shell.recv(65535)

        self.shell.send(cmd.strip() + "\n")
        time.sleep(wait_time)

        output = ""
        start_time = time.time()
        last_chunk_time = time.time()

        while True:
            if time.time() - start_time > max_timeout:
                break

            if self.shell.recv_ready():
                chunk = self.shell.recv(65535).decode('utf-8', errors='ignore')
                output += chunk
                last_chunk_time = time.time()

                if "--more--" in chunk.lower() or "continue" in chunk.lower():
                    self.shell.send(" ")
                    time.sleep(0.05)
            else:
                if len(output) > 0 and (time.time() - last_chunk_time >= 0.5):
                    tail = output[-200:].strip()
                    last_line = tail.splitlines()[-1] if tail.splitlines() else ""
                    if self.prompt_pattern.search(last_line):
                        break
                    if time.time() - last_chunk_time >= 1.5:
                        break
                time.sleep(0.1)

        return output

    def get_provisioned_onts(self):
        raw_disc = self.send_command("show ont discovered", wait_time=0.5, max_timeout=15)
        onts = []

        disc_pattern = re.compile(
            r'^(?P<sn>[0-9A-Fa-f]{6,12})\s+(?P<vendor>\S+)\s+(?P<sub_info>.*?)\r?\n'
            r'\s+ONT ID:\s*(?P<ont_id>\S+)\r?\n'
            r'(?:\s+Location:\s*(?P<loc>\S+))?',
            re.MULTILINE
        )

        for match in disc_pattern.finditer(raw_disc):
            d = match.groupdict()
            ont_id = d.get("ont_id")
            sn = d.get("sn")
            loc = d.get("loc")
            desc = f"PON Port {loc}" if loc else f"Calix ONT ({ont_id})"

            onts.append({
                "id": ont_id,
                "sn": sn,
                "model": "Calix ONT",
                "status": "enabled",
                "desc": desc
            })

        if not onts:
            raw_ont = self.send_command("show ont", wait_time=0.5, max_timeout=15)
            fallback_pattern = re.compile(
                r'^(?P<id>\d+)\s+.*?\r?\n(?:\s+Last Location:\s*(?P<loc>\S+))?',
                re.MULTILINE
            )
            for match in fallback_pattern.finditer(raw_ont):
                d = match.groupdict()
                loc = d.get("loc")
                desc = f"PON Port {loc}" if loc else f"ONT {d['id']}"
                onts.append({
                    "id": d["id"],
                    "sn": d["id"],
                    "model": "Calix ONT",
                    "status": "enabled",
                    "desc": desc
                })

        return onts

    def _parse_log_blocks(self, raw_text):
        """Helper to parse multi-line timestamped log blocks from show alarm / show event-log."""
        entries = []
        pattern = re.compile(
            r'^(?P<time>\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s+(?P<severity>\w+)\s+(?P<target>[^\r\n]+)\r?\n'
            r'(?:\s+"(?P<details>[^"]+)")?',
            re.MULTILINE
        )

        for match in pattern.finditer(raw_text):
            m = match.groupdict()
            t_str = m["time"]
            sev = m["severity"].lower()
            target = m["target"].strip()
            details = m["details"] or target

            # Create deterministic positive 31-bit integer sequence ID
            raw_key = f"{t_str}_{target}_{details}"
            seq = int(hashlib.md5(raw_key.encode()).hexdigest()[:7], 16)

            entries.append({
                "seq": seq,
                "time": t_str,
                "target": target,
                "severity": sev,
                "details": details
            })

        return entries

    def get_alarm_log(self):
        raw = self.send_command("show alarm", wait_time=0.5, max_timeout=15)
        parsed = self._parse_log_blocks(raw)
        return [
            {
                "seq": item["seq"],
                "time": item["time"],
                "target": item["target"],
                "description": item["details"],
                "state": item["severity"]
            }
            for item in parsed
        ]

    def get_event_log(self):
        raw = self.send_command("show event-log", wait_time=0.5, max_timeout=15)
        parsed = self._parse_log_blocks(raw)
        return [
            {
                "seq": item["seq"],
                "time": item["time"],
                "target": item["target"],
                "details": item["details"]
            }
            for item in parsed
        ]

    def get_ont_details(self, ont_identifier):
        raw_output = self.send_command(f"show ont {ont_identifier}", wait_time=0.4, max_timeout=8)

        rx_power_match = re.search(r'rx power:\s*(?P<rx>[-\d\.]+)', raw_output, re.IGNORECASE)
        rx_power = float(rx_power_match.group("rx")) if rx_power_match else -21.5

        sn_match = re.search(r'serial number:\s*(?P<sn>\S+)', raw_output, re.IGNORECASE)
        sn = sn_match.group("sn") if sn_match else ont_identifier

        profile_match = re.search(r'profile:\s*(?P<profile>\S+)', raw_output, re.IGNORECASE)
        model = profile_match.group("profile") if profile_match else "Calix ONT"

        status_match = re.search(r'admin-state\s*:\s*(?P<status>\S+)', raw_output, re.IGNORECASE)
        status = status_match.group("status") if status_match else "enabled"

        if status != "enabled" or rx_power < -29.0:
            score = 40
        elif rx_power >= -23.0:
            score = 100
        else:
            score = 75

        return {
            "vendor": "Calix",
            "model": model,
            "sn": sn,
            "site_name": ont_identifier,
            "firmwareVersion": "Calix E7 OS",
            "status": status,
            "rx_power_dbm": rx_power,
            "experience_score": score,
            "authorized": True,
            "site_mismatch": False
        }

    def reboot_ont(self, ont_identifier):
        out = self.send_command(f"reset ont {ont_identifier}", wait_time=0.8, max_timeout=8)
        return "success" in out.lower() or "reset" in out.lower() or len(out) > 0

    def disconnect(self):
        try:
            if self.shell:
                self.shell.close()
            if self.client:
                self.client.close()
        except Exception:
            pass
