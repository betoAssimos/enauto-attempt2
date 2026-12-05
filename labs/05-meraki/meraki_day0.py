"""Meraki MX Day-0 review. Run with: python meraki_day0.py

Setup: python -m pip install requests python-dotenv
.env: MERAKI_DASHBOARD_API_KEY, MERAKI_ORG_ID. Optional: MERAKI_BASE_URL.
Set SERIAL and NETWORK_NAME below. Use an existing appliance or combined network
with its branch settings configured (directly or via a Dashboard template).

Day 0
- Authenticate with the Dashboard API key. Find the network and inventory serial.
- If the MX is new to the organization, claim its serial into organization inventory.
- Claim that serial into the branch network. The network holds its configuration.
- Give the WAN interface internet access, then power on the MX.
- Check that this serial is online in this network and its configuration is up to date
  on the Dashboard appliance status page. Availability may lag by five minutes.
"""
import os
import time

import requests
from dotenv import load_dotenv

load_dotenv(override=True)
BASE_URL = os.getenv("MERAKI_BASE_URL", "https://api.meraki.com/api/v1").rstrip("/")
ORG_ID = os.environ["MERAKI_ORG_ID"]
API_KEY = os.environ["MERAKI_DASHBOARD_API_KEY"]


#################### FUNCTIONS #########################
def get_networks(session):
    """List the organization's networks, following Dashboard pagination."""
    url = f"{BASE_URL}/organizations/{ORG_ID}/networks"
    networks = []
    while url:
        r = session.get(url, timeout=30)
        r.raise_for_status()
        networks.extend(r.json())
        url = r.links.get("next", {}).get("url")
    return networks


def get_inventory_device(session, serial):
    """Look up a serial in organization inventory. A missing serial returns None."""
    url = f"{BASE_URL}/organizations/{ORG_ID}/inventory/devices/{serial}"
    r = session.get(url, timeout=30)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def post_org_claim(session, claim):
    """Add a new serial to the organization's inventory."""
    r = session.post(f"{BASE_URL}/organizations/{ORG_ID}/inventory/claim", json=claim, timeout=30)
    r.raise_for_status()
    return r.json()


def post_network_claim(session, network_id, claim):
    """Assign the serial to the preconfigured Dashboard network."""
    r = session.post(f"{BASE_URL}/networks/{network_id}/devices/claim", json=claim, timeout=30)
    r.raise_for_status()
    result = r.json()
    if result.get("errors") or result.get("serials") != claim["serials"]:
        raise RuntimeError(f"Dashboard did not confirm the network claim: {result}")
    return result


def get_availability(session, serial, network_id):
    url = f"{BASE_URL}/organizations/{ORG_ID}/devices/availabilities"
    r = session.get(url, params={"serials[]": serial, "networkIds[]": network_id}, timeout=30)
    r.raise_for_status()
    for row in r.json():
        if row["serial"] == serial and row["network"]["id"] == network_id:
            return row["status"]
    return "not reported"


#################### HELPERS #########################
def find_network(networks, name):
    matches = [network for network in networks if network["name"] == name]
    if len(matches) > 1:
        raise ValueError(f"Multiple networks named {name!r}. Select the intended network by ID.")
    return matches[0] if matches else None


def build_claim(serial):
    return {"serials": [serial]}


def wait_for_online(session, serial, network_id, attempts=30, interval=30):
    for attempt in range(attempts):
        status = get_availability(session, serial, network_id)
        print("Dashboard availability:", status)
        if status == "online":
            return status
        if attempt + 1 < attempts:
            time.sleep(interval)
    raise TimeoutError(f"{serial} did not report online in {network_id} during this check.")


if __name__ == "__main__":
    SERIAL = "Q234-ABCD-5678"
    NETWORK_NAME = "Branch07"

    with requests.Session() as session:
        session.headers.update({"Authorization": f"Bearer {API_KEY}", "Accept": "application/json"})
        networks = get_networks(session)
        network = find_network(networks, NETWORK_NAME)
        device = get_inventory_device(session, SERIAL)

        if network is None:
            print("Branch network not found:", NETWORK_NAME)
        elif "appliance" not in network["productTypes"]:
            print("This network does not support MX appliances:", NETWORK_NAME)
        elif device and device.get("networkId") == network["id"]:
            print("Already assigned. Current availability:", get_availability(session, SERIAL, network["id"]))
            # print("Final state:", wait_for_online(session, SERIAL, network["id"]))
        elif device and device.get("networkId"):
            print("Serial is already assigned to another network:", device["networkId"])
        else:
            claim = build_claim(SERIAL)
            print("Organization claim needed:", device is None)
            print("Network:", network["name"], network["id"], "Claim payload:", claim)
            # if device is None:
            #     print("Organization claim:", post_org_claim(session, claim))
            # print("Network claim:", post_network_claim(session, network["id"], claim))
            # print("Final state:", wait_for_online(session, SERIAL, network["id"]))
