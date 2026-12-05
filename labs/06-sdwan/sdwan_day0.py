"""Catalyst SD-WAN Day-0 review. Run with: python sdwan_day0.py

Example: physical IOS XE WAN edge, Manager 20.16, feature-based device template.
Setup: python -m pip install requests python-dotenv
.env: SDWAN_BASE_URL (https://manager:port), SDWAN_USERNAME, SDWAN_PASSWORD.
For a private CA, set REQUESTS_CA_BUNDLE to its PEM file. Set the lab values below.

Day 0
- Assign the router to its Validator (vBond) profile in Cisco PnP Connect.
- Sync and authorize the WAN Edge List in Manager, then distribute it to the controllers.
- Find the authorized chassis and the device template prepared for its model.
- Get the template's input fields, fill the branch values, preview, and attach.
- At first boot the edge uses the WAN to reach PnP, discover vBond, and join Manager.
- Check the attach action, then check reachability and template sync for this edge.
"""
import os
import time

import requests
from dotenv import load_dotenv

load_dotenv(override=True)
BASE_URL = os.environ["SDWAN_BASE_URL"].rstrip("/")
API = f"{BASE_URL}/dataservice"
USERNAME = os.environ["SDWAN_USERNAME"]
PASSWORD = os.environ["SDWAN_PASSWORD"]


#################### FUNCTIONS #########################
def get_token(session):
    """Authenticate with form data, keep JSESSIONID in the session, and fetch XSRF."""
    form = {"j_username": USERNAME, "j_password": PASSWORD}
    r = session.post(f"{BASE_URL}/j_security_check", data=form, timeout=30)
    r.raise_for_status()
    if r.text.strip() or "JSESSIONID" not in session.cookies:
        raise RuntimeError("Manager login failed.")
    r = session.get(f"{API}/client/token", timeout=30)
    r.raise_for_status()
    token = r.text.strip()
    if not token or token.startswith("<"):
        raise RuntimeError("Manager did not return an XSRF token.")
    return token


def get_wan_edges(session):
    r = session.get(f"{API}/system/device/vedges", timeout=30)
    r.raise_for_status()
    body = r.json()
    return body["data"] if isinstance(body, dict) else body


def get_device_templates(session):
    r = session.get(f"{API}/template/device", timeout=30)
    r.raise_for_status()
    return r.json()["data"]


def get_template_input(session, template_id, uuid):
    """This POST retrieves the variable row for one device and template."""
    request = {"templateId": template_id, "deviceIds": [uuid], "isEdited": False, "isMasterEdited": False}
    r = session.post(f"{API}/template/device/config/input", json=request, timeout=30)
    r.raise_for_status()
    return r.json()


def preview_config(session, template_id, row):
    request = {"templateId": template_id, "device": row, "isEdited": False, "isMasterEdited": False}
    r = session.post(f"{API}/template/device/config/config", json=request, timeout=30)
    r.raise_for_status()
    if not r.text.strip() or r.text.lstrip().startswith("<"):
        raise RuntimeError("Manager did not return the rendered configuration.")
    return r.text


def post_attach(session, payload):
    r = session.post(f"{API}/template/device/config/attachfeature", json=payload, timeout=30)
    r.raise_for_status()
    return r.json()["id"]


def get_action(session, action_id):
    r = session.get(f"{API}/device/action/status/{action_id}", timeout=30)
    r.raise_for_status()
    return r.json()


#################### HELPERS #########################
def find_edge(edges, uuid):
    for edge in edges:
        if edge.get("uuid") == uuid:
            return edge
    return None


def find_template(templates, name):
    matches = [template for template in templates if template["templateName"] == name]
    if len(matches) > 1:
        raise ValueError(f"Multiple templates named {name!r}. Select a unique template.")
    return matches[0] if matches else None


def build_attach(inputs, uuid, template_id, hostname, system_ip, params):
    source, = inputs["data"]  # One device was requested.
    if source.get("csv-deviceId") != uuid:
        raise ValueError("Manager returned input for another device.")
    columns = inputs.get("header", {}).get("columns", [])
    available = set(source) | {col.get("property") for col in columns}
    unknown = set(params) - available
    if unknown:
        raise ValueError(f"Check PARAMS against this template's fields: {sorted(unknown)}")

    row = {**source, **params}
    row.update({
        "csv-deviceId": uuid, "csv-templateId": template_id,
        "csv-host-name": hostname, "csv-deviceIP": system_ip,
        "csv-status": "complete", "selected": "true",
    })
    return {"deviceTemplateList": [{
        "templateId": template_id, "device": [row], "isEdited": False, "isMasterEdited": False,
    }]}


def wait_for_action(session, action_id, attempts=60, interval=10):
    """A first-boot attachment can finish as scheduled while the router is offline."""
    for attempt in range(attempts):
        action = get_action(session, action_id)
        for item in action.get("data", []):
            state = (item.get("statusId") or item.get("status") or "").lower()
            print("Attach action:", state)
            if state in {"success", "success_scheduled", "done - success", "done - scheduled"}:
                return state
            if any(word in state for word in ("fail", "error", "cancel", "abort")):
                raise RuntimeError(f"{action_id}: {item.get('activity') or state}")
        if attempt + 1 < attempts:
            time.sleep(interval)
    raise TimeoutError(f"Check attach action {action_id} in Manager.")


def wait_for_edge(session, uuid, template, attempts=60, interval=15):
    for attempt in range(attempts):
        edge = find_edge(get_wan_edges(session), uuid) or {}
        reachable = edge.get("reachability")
        sync = edge.get("configStatusMessage")
        print("WAN edge:", uuid, "reachability:", reachable, "config:", sync)
        if edge.get("templateId"):
            attached = edge["templateId"] == template["templateId"]
        else:
            attached = edge.get("template") == template["templateName"]
        if reachable == "reachable" and attached and sync == "In Sync":
            return sync
        if attempt + 1 < attempts:
            time.sleep(interval)
    raise TimeoutError(f"{uuid} has not reported reachable and in sync with the selected template.")


if __name__ == "__main__":
    EDGE_UUID = "REPLACE-WITH-WAN-EDGE-UUID"  # From Manager's WAN Edge List.
    TEMPLATE_NAME = "BRANCH-CEDGE-DAY0"
    HOSTNAME = "BRANCH07-WAN01"
    SYSTEM_IP = "10.255.7.1"
    PARAMS = {
        "//system/host-name": HOSTNAME,
        "//system/system-ip": SYSTEM_IP,
        "//system/site-id": "7",
        # Add WAN/VPN/interface fields if your template makes them device-specific.
    }

    with requests.Session() as session:
        session.headers.update({"Accept": "application/json"})
        token = get_token(session)
        session.headers.update({"X-XSRF-TOKEN": token})
        try:
            edge = find_edge(get_wan_edges(session), EDGE_UUID)
            template = find_template(get_device_templates(session), TEMPLATE_NAME)

            if edge is None:
                print("WAN edge not found in Manager:", EDGE_UUID)
            elif template is None:
                print("Device template not found:", TEMPLATE_NAME)
            elif template.get("configType") != "template":
                print("Select a feature-based device template:", TEMPLATE_NAME)
            elif edge.get("validity") != "valid":
                print("Check the WAN edge authorization:", edge.get("validity"))
            elif edge.get("templateId") == template["templateId"] or edge.get("template") == TEMPLATE_NAME:
                print("Already assigned. Current config state:", edge.get("configStatusMessage"))
                # print("Final state:", wait_for_edge(session, EDGE_UUID, template))
            elif edge.get("templateId") or edge.get("configGroupId"):
                print("WAN edge already has a different template or configuration group.")
            else:
                template_id = template["templateId"]
                inputs = get_template_input(session, template_id, EDGE_UUID)
                print("Input row from Manager:", inputs["data"][0])
                payload = build_attach(inputs, EDGE_UUID, template_id, HOSTNAME, SYSTEM_IP, PARAMS)
                print("Attach payload:", payload)
                row = payload["deviceTemplateList"][0]["device"][0]
                print("Config preview:", preview_config(session, template_id, row))
                # action_id = post_attach(session, payload)
                # print("Action ID:", action_id)
                # print("Attach result:", wait_for_action(session, action_id))
                # print("Final state:", wait_for_edge(session, EDGE_UUID, template))
        finally:
            session.post(f"{BASE_URL}/logout", params={"nocache": time.time_ns()}, timeout=15, allow_redirects=False)
