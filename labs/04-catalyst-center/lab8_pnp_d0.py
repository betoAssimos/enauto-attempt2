import os
import time

import requests
import urllib3
from requests.auth import HTTPBasicAuth
from dotenv import load_dotenv

load_dotenv(override=True)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_URL = os.environ["CATC_BASE_URL"]
USERNAME = os.environ["CATC_USERNAME"]
PASSWORD = os.environ["CATC_PASSWORD"]

#################### FUNCTIONS #########################
def get_token(session):
    """Get a token from the Catalyst Center API."""
    url = f"{BASE_URL}/dna/system/api/v1/auth/token"
    r = session.post(url, auth=HTTPBasicAuth(USERNAME, PASSWORD), timeout=30)
    r.raise_for_status()
    return r.json()["Token"]

def get_pnp_devices(session):
    """Get all devices in the PnP database."""
    url = f"{BASE_URL}/dna/intent/api/v1/onboarding/pnp-device"
    r = session.get(url, timeout=30)
    r.raise_for_status()
    return r.json()  # [Likely] bare list, no "response" wrapper

def get_pnp_device(session, device_id):
    """Get one PnP device by its PnP id."""
    url = f"{BASE_URL}/dna/intent/api/v1/onboarding/pnp-device/{device_id}"
    r = session.get(url, timeout=30)
    r.raise_for_status()
    return r.json()

def get_sites(session):
    """Get all sites."""
    url = f"{BASE_URL}/dna/intent/api/v1/site"
    r = session.get(url, timeout=30)
    r.raise_for_status()
    return r.json()["response"]

def post_site_claim(session, claim):
    """Claim a PnP device to a site (Day-0)."""
    url = f"{BASE_URL}/dna/intent/api/v1/onboarding/pnp-device/site-claim"
    r = session.post(url, json=claim, timeout=30)
    r.raise_for_status()
    return r.json()  # [Likely] {"response": "Device Claimed", ...} - no taskId

#################### HELPERS #########################
def find_pnp_device(devices, serial):
    """Return the PnP device matching a serial number, or None."""
    for device in devices:
        if device.get("deviceInfo", {}).get("serialNumber") == serial:
            return device
    return None

def find_site(sites, hierarchy):
    """Return the site matching a name hierarchy, or None."""
    for site in sites:
        if site.get("siteNameHierarchy") == hierarchy:
            return site
    return None

def build_claim(device_id, site_id, image_id, config_id, params):
    """Build the site-claim payload."""
    return {
        "deviceId": device_id,
        "siteId": site_id,
        "type": "Default",
        "imageInfo": {"imageId": image_id, "skip": False},
        "configInfo": {
            "configId": config_id,
            "configParameters": [{"key": k, "value": v} for k, v in params.items()],
        },
    }

def wait_for_state(session, device_id, target="Provisioned", attempts=60, interval=10):
    """Poll PnP state until target or Error."""
    for _ in range(attempts):
        state = get_pnp_device(session, device_id).get("deviceInfo", {}).get("state")
        print("PnP state:", state)
        if state == target:
            return state
        if state == "Error":
            raise RuntimeError("PnP onboarding failed")
        time.sleep(interval)
    raise TimeoutError(f"device did not reach {target}")

if __name__ == "__main__":
    SERIAL = "FOC1234X0AB"
    SITE = "Global/US/Branch07"
    IMAGE_ID = "ios-xe-17.12.img.uuid"
    CONFIG_ID = "day0-branch-template-uuid"
    PARAMS = {"HOSTNAME": "BRANCH07-SW01", "MGMT_IP": "10.7.0.2"}

    with requests.Session() as session:
        session.verify = False
        session.headers.update({"Accept": "application/json"})
        token = get_token(session)
        session.headers.update({"X-Auth-Token": token, "Content-Type": "application/json"})

        pnp_devices = get_pnp_devices(session)
        print("PnP devices:", len(pnp_devices))
        for d in pnp_devices:
            info = d.get("deviceInfo", {})
            print(info.get("serialNumber"), info.get("state"))

        sites = get_sites(session)
        device = find_pnp_device(pnp_devices, SERIAL)
        site = find_site(sites, SITE)

        if not pnp_devices:
            print("BLOCKED: PnP database is empty")
        elif device is None:
            print(f"Serial {SERIAL} not in PnP database")
        elif site is None:
            print(f"Site {SITE} not found")
        elif device["deviceInfo"].get("state") != "Unclaimed":
            print("Device not Unclaimed:", device["deviceInfo"].get("state"))
        else:
            claim = build_claim(device["id"], site["id"], IMAGE_ID, CONFIG_ID, PARAMS)
            print("Claim payload:", claim)
            # result = post_site_claim(session, claim)
            # print(result)
            # final = wait_for_state(session, device["id"])
            # print("Final state:", final)