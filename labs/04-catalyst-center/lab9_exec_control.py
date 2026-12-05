import os
import json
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
    """Get an authentication token from Catalyst Center API"""
    url = f"{BASE_URL}/dna/system/api/v1/auth/token"
    r = session.post(url, auth=HTTPBasicAuth(USERNAME, PASSWORD), timeout=30)
    r.raise_for_status()
    return r.json()["Token"]

def get_device_list(session):
    """Get a list of network devices from DNAC"""
    url = f"{BASE_URL}/dna/intent/api/v1/network-device"
    r = session.get(url, timeout=30)
    r.raise_for_status()
    return r.json()

def get_sites(session):
    """Get a list of sites from DNAC"""
    url = f"{BASE_URL}/dna/intent/api/v1/site"
    r = session.get(url, timeout=30)
    r.raise_for_status()
    return r.json()

def get_task(task_id, session):
    url = f"{BASE_URL}/dna/intent/api/v1/task/{task_id}"
    r = session.get(url, timeout=30)
    r.raise_for_status()

    task = r.json()["response"]
    print("End time:", task.get("endTime"))
    print("Is error:", task.get("isError"))
    print("Failure reason:", task.get("failureReason"))
    return task

def wait_for_task(task_id, session, timeout=30):
    for _ in range(timeout):
        t = get_task(task_id, session)
        if t.get("endTime"):
            if t.get("isError"):
                raise RuntimeError(t.get("failureReason", "task failed"))
            return t
        time.sleep(2)
    raise TimeoutError("task did not complete in time")

def run_command(session, payload):
    url = f"{BASE_URL}/dna/intent/api/v1/network-device-poller/cli/read-request"
    r = session.post(url, json=payload, timeout=30)
    print(f"{r.status_code}")
    r.raise_for_status()
    return r.json()

def get_cmd_output(session, file_id):
    file_url = f"{BASE_URL}/dna/intent/api/v1/file/{file_id}"
    r = session.get(file_url, timeout=30)
    r.raise_for_status()
    return r.json()

#################### HELPERS #########################
def select_device_ids(devices, hostname, status):
    """Return UUIDs of devices matching hostname and reachability status."""
    selected = []
    for device in devices:
        if device.get("hostname") == hostname and device.get("reachabilityStatus") == status:
            selected.append(device.get("id"))
    return selected

def parse_command_output(file_content, command):
    """Return {deviceUuid: output}; raise on FAILURE/BLOCKLISTED or missing command."""
    outputs = {}
    for entry in file_content:
        responses = entry["commandResponses"]
        failure = responses["FAILURE"]
        blocked = responses["BLOCKLISTED"]
        success = responses["SUCCESS"]
        if failure or blocked:
            raise RuntimeError(f"Failure: {failure} | Blocklisted: {blocked}")
        if command not in success:
            raise RuntimeError(f"{command} missing from SUCCESS")
        outputs[entry.get("deviceUuid")] = success[command]
    return outputs

if __name__ == "__main__":
    with requests.Session() as session:
        session.verify = False
        session.headers.update({"Accept": "application/json"})
        token = get_token(session)
        session.headers.update({"X-Auth-Token": token, "Content-Type": "application/json"})
        print("Authenticated; token length:", len(token))
        devices = get_device_list(session)
        #print("Top-level type:", type(devices))
        #print("Top-level keys:", devices.keys())

        #print("Response type:", type(devices["response"]))
        print("Device count:", len(devices["response"]))
        #first_device = devices["response"][0]
        #print(first_device.get("locationName", "Unknown"))
        #print(first_device.get("invalidField", "Unknown"))
        #print(first_device["invalidField"])
        #for device in devices["response"]:
        #print(f"Hostname: {device["hostname"]} | IP: {device["managementIpAddress"]} | Status: {device["reachabilityStatus"]} | ID: {device["id"]}")

        #for device in devices["response"]:
        #    if device["reachabilityStatus"] == "Unreachable":
        #        print(f"Hostname: {device["hostname"]} | IP: {device["managementIpAddress"]}")

        selected_ids = select_device_ids(devices["response"], "sw4", "Reachable")

        print(f"Selected ID from SW1: {selected_ids}")
        print(type(selected_ids))
        print(type(selected_ids[0]))

        print(selected_ids)
        print([selected_ids])
        payload = {
            "commands": ["show running-config interface Vlan1"],
            "deviceUuids": selected_ids
        }

        print("##########################")
        cmd_run = run_command(session, payload)
        #print(json.dumps(cmd_run, indent=2))
        task_id = cmd_run["response"]["taskId"]
        print("##########################")
        print(task_id)
        print("##########################")
        task_result = wait_for_task(task_id, session)
        #print(json.dumps(task_result, indent=2))
        file_id = json.loads(task_result["progress"])["fileId"]
        progress = get_cmd_output(session, file_id)
        # print(json.dumps(progress, indent=2))

        outputs = parse_command_output(progress, "show running-config interface Vlan1")
        for device_uuid, cli_output in outputs.items():
            print(cli_output)