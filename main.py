import json
import os
import datetime
import time
from typing import Any
from uuid import UUID

import requests
from urllib.parse import urljoin
import authentik_client
from authentik_client.rest import ApiException

print(f"({datetime.datetime.now()})[INFO] Starting...")
# ===
refresh_seconds = int(os.environ.get("REFRESH_SECONDS", 60))

authentik_api = os.environ["AUTHENTIK_API"]
pelican_api = os.environ["PELICAN_API"]
authentik_key = os.environ["AUTHENTIK_KEY"]
pelican_key = os.environ["PELICAN_KEY"]

instance_uid = os.environ["MC_INSTANCE_UID"]
op_level = int(os.environ.get("MC_OP_LEVEL", 2))

auth_player_group = os.environ["AUTHENTIK_PLAYERS_GROUP_UUID"]
auth_admins_group = os.environ["AUTHENTIK_ADMINS_GROUP_UUID"]
mc_username_attribute = os.environ["AUTHENTIK_MC_USERNAME_ATTRIBUTE"]
# ===
print(f"({datetime.datetime.now()})[INFO] LOADED ENV VARS")

auth_player_group_uid = UUID(auth_player_group)
auth_admin_group_uid = UUID(auth_admins_group)

# init authentik
auth_config = authentik_client.Configuration(
    host=authentik_api,
    access_token=authentik_key
)

# init pelican
pelican_api_headers = {
    "Authorization": f"Bearer {pelican_key}",
    "Accept": "application/json",
    "Content-Type": "application/json"
}

print(f"({datetime.datetime.now()})[INFO] INIT SUCCESS")

# get user id
def get_users_recursive(uuid: UUID, past=None) -> set:
    if past is None:
        past: set = set()

    with authentik_client.ApiClient(auth_config) as api_client:
        api_instance = authentik_client.CoreApi(api_client)

        try:
            print(f"({datetime.datetime.now()})[DEBUG] Retrieving recursively users of {uuid}")
            result = api_instance.core_groups_retrieve(group_uuid=uuid, include_children=True, include_users=True, _request_timeout=30)
        except ApiException as e:
            print(f"({datetime.datetime.now()})[ERR] AUTHENTIK TIMEOUT/ERROR, exit ({e})")
            raise e

    for user in result.users:
        past.add(user)

    if len(result.children) > 0:
        for ch in result.children:
            past = past | get_users_recursive(ch)

    return past

def get_mc_username(user_id: int) -> str | None:
    with authentik_client.ApiClient(auth_config) as api_client:
        api_instance = authentik_client.CoreApi(api_client)

        try:
            print(f"({datetime.datetime.now()})[DEBUG] Getting mc username of {user_id}")
            result = api_instance.core_users_retrieve(user_id, _request_timeout=30)
        except ApiException as e:
            print(f"({datetime.datetime.now()})[ERR] AUTHENTIK TIMEOUT/ERROR, exit ({e})")
            raise e

    if result.attributes[mc_username_attribute] == '':
        return None
    else:
        return result.attributes[mc_username_attribute]


def get_json(filename: str) -> Any:
    params = {
        "file": filename
    }
    try:
        file = requests.get(urljoin(pelican_api, f"servers/{instance_uid}/files/contents"),
                            headers=pelican_api_headers, params=params, timeout=30)
    except requests.exceptions.Timeout as e:
        print(f"({datetime.datetime.now()})[ERR] PELICAN TIMEOUT ({e})")
        raise e
    return file.json()


def send_command(command: str):
    data = json.dumps({
        "command" : command
    })
    try:
        print(f"({datetime.datetime.now()})[DEBUG] Sending command {command}")
        requests.post(urljoin(pelican_api, f"servers/{instance_uid}/command"),
                            headers=pelican_api_headers, data=data, timeout=30)
    except requests.exceptions.Timeout as e:
        print(f"({datetime.datetime.now()})[ERR] PELICAN TIMEOUT ({e})")
        raise e


def update():
    print(f"({datetime.datetime.now()})[INFO] UPDATE LOOP")
    # check if server is up. if not return
    try:
        server_status = requests.get(urljoin(pelican_api, f"servers/{instance_uid}/resources"), headers=pelican_api_headers, timeout=30)
    except requests.exceptions.Timeout as e:
        print(f"({datetime.datetime.now()})[ERR] PELICAN TIMEOUT, exit ({e})")
        return

    if server_status.json()["attributes"]["current_state"] != "running":
        print(f"({datetime.datetime.now()})[INFO] Server not running, exit")
        return


    # authentik :)
    player_usernames = []
    admin_usernames = []
    try:
        player_ids = get_users_recursive(auth_player_group_uid)
        for player_id in player_ids:
            username = get_mc_username(player_id)
            if username is not None:
                player_usernames.append(username)


        admin_ids = get_users_recursive(auth_admin_group_uid)
        for player_id in admin_ids:
            username = get_mc_username(player_id)
            if username is not None:
                admin_usernames.append(username)

    except ApiException as e:
        print(f"({datetime.datetime.now()})[ERR] AUTHENTIK ERROR, exit ({e})")
        return

    print(f"({datetime.datetime.now()})[DEBUG] players: {player_usernames}")
    print(f"({datetime.datetime.now()})[DEBUG] admins: {admin_usernames}")

    # == WHITELIST
    whitelist = get_json("whitelist.json")
    whitelist_remove: list[str] = []
    for player in whitelist:
        if player["name"] not in player_usernames:
            whitelist_remove.append(player["name"])
        elif player["name"] in player_usernames: # prevent log spam
            player_usernames.remove(player["name"])

    for user in player_usernames:
        send_command(f"easywhitelist add {user}")

    for user in whitelist_remove:
        send_command(f"easywhitelist remove {user}")
    # ==

    # == OPS
    ops = get_json("ops.json")
    ops_remove: list[str] = []
    for player in ops:
        if player["level"] == op_level and player["name"] not in admin_usernames:
            ops_remove.append(player["name"])
        elif player["level"] == op_level and player["name"] in admin_usernames: # prevent log spam
            admin_usernames.remove(player["name"])
        elif player["name"] in admin_usernames and player["level"] != op_level:
            admin_usernames.remove(player["name"])

    for user in admin_usernames:
        send_command(f"easyop {user}")
    for user in ops_remove:
        send_command(f"easydeop {user}")
    # ==

    print(f"({datetime.datetime.now()})[INFO] UPDATE LOOP DONE. BACK TO SLEEP")

while True:
    try:
        update()
    except Exception as e:
        print(f"({datetime.datetime.now()})[ERR] UPDATE FAILED. BACK TO SLEEP FOR NEXT LOOP ({e})")
    time.sleep(refresh_seconds)