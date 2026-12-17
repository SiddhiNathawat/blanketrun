import copy
import json
import os
import threading
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from seed_data import get_seed_data, now_iso

USE_LOCAL_STORE = os.environ.get("USE_LOCAL_STORE", "true").lower() == "true"

CP_TABLE_NAME = os.environ.get("CP_TABLE_NAME", "BlanketRun_CollectionPoints")
SH_TABLE_NAME = os.environ.get("SH_TABLE_NAME", "BlanketRun_Shelters")
CL_TABLE_NAME = os.environ.get("CL_TABLE_NAME", "BlanketRun_Claims")

# Thread-safe local store for instant laptop testing
_LOCK = threading.Lock()
_LOCAL_DB = {
    "collection_points": {},
    "shelters": {},
    "claims": {},
}


def _init_local_db():
    cps, shs, cls = get_seed_data()
    _LOCAL_DB["collection_points"] = {x["collection_point_id"]: copy.deepcopy(x) for x in cps}
    _LOCAL_DB["shelters"] = {x["shelter_id"]: copy.deepcopy(x) for x in shs}
    _LOCAL_DB["claims"] = {x["claim_id"]: copy.deepcopy(x) for x in cls}


_init_local_db()

if not USE_LOCAL_STORE:
    dynamodb = boto3.resource("dynamodb")
    ddb_client = boto3.client("dynamodb")
    cp_table = dynamodb.Table(CP_TABLE_NAME)
    sh_table = dynamodb.Table(SH_TABLE_NAME)
    cl_table = dynamodb.Table(CL_TABLE_NAME)
else:
    dynamodb = ddb_client = cp_table = sh_table = cl_table = None


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return int(obj) if obj % 1 == 0 else float(obj)
        return super().default(obj)


def _response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
            "Access-Control-Allow-Methods": "GET,POST,PATCH,OPTIONS",
        },
        "body": json.dumps(body, cls=DecimalEncoder),
    }


def _parse_body(event):
    raw = event.get("body")
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    return json.loads(raw)


def _to_plain(obj):
    return json.loads(json.dumps(obj, cls=DecimalEncoder))


def _get_dashboard():
    if USE_LOCAL_STORE:
        with _LOCK:
            return _response(
                200,
                {
                    "collection_points": list(_LOCAL_DB["collection_points"].values()),
                    "shelters": list(_LOCAL_DB["shelters"].values()),
                    "claims": sorted(
                        _LOCAL_DB["claims"].values(),
                        key=lambda c: c.get("updated_at", ""),
                        reverse=True,
                    ),
                    "mode": "LOCAL_STORE",
                },
            )
    cps = _to_plain(cp_table.scan().get("Items", []))
    shs = _to_plain(sh_table.scan().get("Items", []))
    cls = _to_plain(cl_table.scan().get("Items", []))
    cls.sort(key=lambda c: c.get("updated_at", ""), reverse=True)
    return _response(
        200,
        {
            "collection_points": cps,
            "shelters": shs,
            "claims": cls,
            "mode": "AWS_DYNAMODB",
        },
    )


def _reset_demo():
    cps, shs, cls = get_seed_data()
    if USE_LOCAL_STORE:
        with _LOCK:
            _init_local_db()
        return _response(200, {"message": "Demo data reset (local store)."})

    for tbl, pk in [
        (cp_table, "collection_point_id"),
        (sh_table, "shelter_id"),
        (cl_table, "claim_id"),
    ]:
        items = tbl.scan().get("Items", [])
        with tbl.batch_writer() as batch:
            for item in items:
                batch.delete_item(Key={pk: item[pk]})

    with cp_table.batch_writer() as batch:
        for item in cps:
            batch.put_item(Item=item)
    with sh_table.batch_writer() as batch:
        for item in shs:
            batch.put_item(Item=item)
    with cl_table.batch_writer() as batch:
        for item in cls:
            batch.put_item(Item=item)

    return _response(200, {"message": "Demo data reset (DynamoDB)."})


def _create_claim(body):
    volunteer_name = (body.get("volunteer_name") or "Volunteer").strip()
    cp_id = body.get("collection_point_id")
    shelter_id = body.get("shelter_id")
    item_type = body.get("item_type")
    quantity = int(body.get("quantity", 0))

    if not all([cp_id, shelter_id, item_type]) or quantity <= 0:
        return _response(400, {"error": "Valid collection_point_id, shelter_id, item_type, and quantity > 0 are required."})

    claim_id = f"CLM-{str(uuid.uuid4())[:6].upper()}"
    ts = now_iso()
    claim = {
        "claim_id": claim_id,
        "volunteer_name": volunteer_name,
        "collection_point_id": cp_id,
        "shelter_id": shelter_id,
        "item_type": item_type,
        "quantity": quantity,
        "status": "CLAIMED",
        "previous_status": "CLAIMED",
        "excess_qty": 0,
        "adjustment_note": "",
        "updated_at": ts,
    }

    if USE_LOCAL_STORE:
        with _LOCK:
            cp = _LOCAL_DB["collection_points"].get(cp_id)
            if not cp or item_type not in cp["items"]:
                return _response(404, {"error": "Collection point or item type not found."})
            avail = cp["items"][item_type]["available_qty"]
            if avail < quantity:
                return _response(
                    409,
                    {
                        "error": f"Conflict: insufficient stock for {item_type}. Requested {quantity}, only {avail} available.",
                        "available_qty": avail,
                    },
                )
            cp["items"][item_type]["available_qty"] -= quantity
            cp["items"][item_type]["reserved_qty"] += quantity
            _LOCAL_DB["claims"][claim_id] = claim
            return _response(201, {"message": "Bundle claimed atomically.", "claim": claim})

    # AWS DynamoDB atomic transaction with ConditionExpression
    try:
        ddb_client.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": CP_TABLE_NAME,
                        "Key": {"collection_point_id": {"S": cp_id}},
                        "UpdateExpression": "SET #items.#it.available_qty = #items.#it.available_qty - :q, #items.#it.reserved_qty = #items.#it.reserved_qty + :q",
                        "ConditionExpression": "attribute_exists(#items.#it) AND #items.#it.available_qty >= :q",
                        "ExpressionAttributeNames": {"#items": "items", "#it": item_type},
                        "ExpressionAttributeValues": {":q": {"N": str(quantity)}},
                    }
                },
                {
                    "Put": {
                        "TableName": CL_TABLE_NAME,
                        "Item": {
                            "claim_id": {"S": claim_id},
                            "volunteer_name": {"S": volunteer_name},
                            "collection_point_id": {"S": cp_id},
                            "shelter_id": {"S": shelter_id},
                            "item_type": {"S": item_type},
                            "quantity": {"N": str(quantity)},
                            "status": {"S": "CLAIMED"},
                            "previous_status": {"S": "CLAIMED"},
                            "excess_qty": {"N": "0"},
                            "adjustment_note": {"S": ""},
                            "updated_at": {"S": ts},
                        },
                        "ConditionExpression": "attribute_not_exists(claim_id)",
                    }
                },
            ]
        )
        return _response(201, {"message": "Bundle claimed atomically in DynamoDB.", "claim": claim})
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        if code in ("TransactionCanceledException", "ConditionalCheckFailedException"):
            cp_item = _to_plain(cp_table.get_item(Key={"collection_point_id": cp_id}).get("Item", {}))
            avail = cp_item.get("items", {}).get(item_type, {}).get("available_qty", 0)
            return _response(
                409,
                {
                    "error": f"Conflict: insufficient stock for {item_type}. Requested {quantity}, only {avail} available.",
                    "available_qty": avail,
                },
            )
        return _response(500, {"error": str(e)})


def _update_claim(claim_id, body):
    action = body.get("action")  # "PICKED_UP" | "DELIVERED" | "CANCELLED" | "release_excess"
    ts = now_iso()

    if USE_LOCAL_STORE:
        with _LOCK:
            claim = _LOCAL_DB["claims"].get(claim_id)
            if not claim:
                return _response(404, {"error": "Claim not found."})
            cp = _LOCAL_DB["collection_points"][claim["collection_point_id"]]
            sh = _LOCAL_DB["shelters"][claim["shelter_id"]]
            it = claim["item_type"]

            if action == "release_excess":
                excess = int(claim.get("excess_qty", 0))
                if excess <= 0:
                    return _response(400, {"error": "No excess quantity to release."})
                cp["items"][it]["reserved_qty"] = max(0, cp["items"][it]["reserved_qty"] - excess)
                cp["items"][it]["available_qty"] += excess
                claim["quantity"] = max(0, claim["quantity"] - excess)
                claim["excess_qty"] = 0
                claim["adjustment_note"] = f"Released {excess} excess units back to {cp['name']}."
                claim["status"] = claim.get("previous_status", "CLAIMED")
                claim["updated_at"] = ts
                return _response(200, {"message": claim["adjustment_note"], "claim": claim})

            if action == "PICKED_UP":
                claim["status"] = "PICKED_UP"
                claim["previous_status"] = "PICKED_UP"
                claim["updated_at"] = ts
                return _response(200, {"message": "Marked as picked up.", "claim": claim})

            if action == "DELIVERED":
                qty = int(claim["quantity"])
                cp["items"][it]["reserved_qty"] = max(0, cp["items"][it]["reserved_qty"] - qty)
                sh["needed_items"][it]["fulfilled_qty"] += qty
                claim["status"] = "DELIVERED"
                claim["previous_status"] = "DELIVERED"
                claim["excess_qty"] = 0
                claim["adjustment_note"] = ""
                claim["updated_at"] = ts
                return _response(200, {"message": "Delivery confirmed and shelter stock updated.", "claim": claim})

            if action == "CANCELLED":
                qty = int(claim["quantity"])
                cp["items"][it]["reserved_qty"] = max(0, cp["items"][it]["reserved_qty"] - qty)
                cp["items"][it]["available_qty"] += qty
                claim["status"] = "CANCELLED"
                claim["excess_qty"] = 0
                claim["adjustment_note"] = "Claim cancelled; reserved stock returned."
                claim["updated_at"] = ts
                return _response(200, {"message": "Claim cancelled.", "claim": claim})

            return _response(400, {"error": f"Unknown action: {action}"})

    # AWS DynamoDB path
    claim = _to_plain(cl_table.get_item(Key={"claim_id": claim_id}).get("Item"))
    if not claim:
        return _response(404, {"error": "Claim not found."})

    cp_id = claim["collection_point_id"]
    sh_id = claim["shelter_id"]
    it = claim["item_type"]

    if action == "release_excess":
        excess = int(claim.get("excess_qty", 0))
        if excess <= 0:
            return _response(400, {"error": "No excess quantity to release."})
        new_qty = max(0, int(claim["quantity"]) - excess)
        new_status = claim.get("previous_status", "CLAIMED")
        note = f"Released {excess} excess units back to collection point."
        ddb_client.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": CP_TABLE_NAME,
                        "Key": {"collection_point_id": {"S": cp_id}},
                        "UpdateExpression": "SET #items.#it.reserved_qty = #items.#it.reserved_qty - :ex, #items.#it.available_qty = #items.#it.available_qty + :ex",
                        "ExpressionAttributeNames": {"#items": "items", "#it": it},
                        "ExpressionAttributeValues": {":ex": {"N": str(excess)}},
                    }
                },
                {
                    "Update": {
                        "TableName": CL_TABLE_NAME,
                        "Key": {"claim_id": {"S": claim_id}},
                        "UpdateExpression": "SET quantity = :nq, excess_qty = :z, #st = :st, adjustment_note = :n, updated_at = :ts",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": {
                            ":nq": {"N": str(new_qty)},
                            ":z": {"N": "0"},
                            ":st": {"S": new_status},
                            ":n": {"S": note},
                            ":ts": {"S": ts},
                        },
                    }
                },
            ]
        )
        return _response(200, {"message": note})

    if action == "PICKED_UP":
        cl_table.update_item(
            Key={"claim_id": claim_id},
            UpdateExpression="SET #st = :st, previous_status = :st, updated_at = :ts",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={":st": "PICKED_UP", ":ts": ts},
        )
        return _response(200, {"message": "Marked as picked up."})

    if action == "DELIVERED":
        qty = int(claim["quantity"])
        ddb_client.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": CP_TABLE_NAME,
                        "Key": {"collection_point_id": {"S": cp_id}},
                        "UpdateExpression": "SET #items.#it.reserved_qty = #items.#it.reserved_qty - :q",
                        "ExpressionAttributeNames": {"#items": "items", "#it": it},
                        "ExpressionAttributeValues": {":q": {"N": str(qty)}},
                    }
                },
                {
                    "Update": {
                        "TableName": SH_TABLE_NAME,
                        "Key": {"shelter_id": {"S": sh_id}},
                        "UpdateExpression": "SET needed_items.#it.fulfilled_qty = needed_items.#it.fulfilled_qty + :q",
                        "ExpressionAttributeNames": {"#it": it},
                        "ExpressionAttributeValues": {":q": {"N": str(qty)}},
                    }
                },
                {
                    "Update": {
                        "TableName": CL_TABLE_NAME,
                        "Key": {"claim_id": {"S": claim_id}},
                        "UpdateExpression": "SET #st = :st, previous_status = :st, excess_qty = :z, adjustment_note = :n, updated_at = :ts",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": {
                            ":st": {"S": "DELIVERED"},
                            ":z": {"N": "0"},
                            ":n": {"S": ""},
                            ":ts": {"S": ts},
                        },
                    }
                },
            ]
        )
        return _response(200, {"message": "Delivery confirmed."})

    if action == "CANCELLED":
        qty = int(claim["quantity"])
        ddb_client.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": CP_TABLE_NAME,
                        "Key": {"collection_point_id": {"S": cp_id}},
                        "UpdateExpression": "SET #items.#it.reserved_qty = #items.#it.reserved_qty - :q, #items.#it.available_qty = #items.#it.available_qty + :q",
                        "ExpressionAttributeNames": {"#items": "items", "#it": it},
                        "ExpressionAttributeValues": {":q": {"N": str(qty)}},
                    }
                },
                {
                    "Update": {
                        "TableName": CL_TABLE_NAME,
                        "Key": {"claim_id": {"S": claim_id}},
                        "UpdateExpression": "SET #st = :st, excess_qty = :z, adjustment_note = :n, updated_at = :ts",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": {
                            ":st": {"S": "CANCELLED"},
                            ":z": {"N": "0"},
                            ":n": {"S": "Claim cancelled; reserved stock returned."},
                            ":ts": {"S": ts},
                        },
                    }
                },
            ]
        )
        return _response(200, {"message": "Claim cancelled."})

    return _response(400, {"error": f"Unknown action: {action}"})


def _update_shelter_need(shelter_id, body):
    item_type = body.get("item_type")
    new_requested = int(body.get("requested_qty", -1))
    if not item_type or new_requested < 0:
        return _response(400, {"error": "item_type and requested_qty >= 0 required."})

    ts = now_iso()

    def apply_excess_logic(sh, claims_list, update_claim_fn):
        fulfilled = int(sh["needed_items"][item_type]["fulfilled_qty"])
        active_statuses = {"CLAIMED", "PICKED_UP", "NEEDS_ADJUSTMENT"}
        active = [
            c
            for c in claims_list
            if c["shelter_id"] == shelter_id
            and c["item_type"] == item_type
            and c["status"] in active_statuses
        ]
        total_active = sum(int(c["quantity"]) for c in active)
        overflow = (fulfilled + total_active) - new_requested
        flagged = 0

        if overflow > 0:
            remaining = overflow
            for c in active:
                if remaining <= 0:
                    break
                qty = int(c["quantity"])
                ex = min(qty, remaining)
                remaining -= ex
                prev = c.get("previous_status") or (c["status"] if c["status"] != "NEEDS_ADJUSTMENT" else "CLAIMED")
                note = f"Shelter lowered need to {new_requested}. {ex} unit(s) are now excess—release back to collection point."
                update_claim_fn(c["claim_id"], "NEEDS_ADJUSTMENT", prev, ex, note, ts)
                flagged += 1
        return flagged, overflow

    if USE_LOCAL_STORE:
        with _LOCK:
            sh = _LOCAL_DB["shelters"].get(shelter_id)
            if not sh or item_type not in sh["needed_items"]:
                return _response(404, {"error": "Shelter or item_type not found."})
            sh["needed_items"][item_type]["requested_qty"] = new_requested

            def upd_local(cid, st, prev, ex, note, t):
                c = _LOCAL_DB["claims"][cid]
                c["status"] = st
                c["previous_status"] = prev
                c["excess_qty"] = ex
                c["adjustment_note"] = note
                c["updated_at"] = t

            flagged, overflow = apply_excess_logic(sh, list(_LOCAL_DB["claims"].values()), upd_local)
            return _response(
                200,
                {
                    "message": f"Updated {sh['name']} ({item_type}) need to {new_requested}.",
                    "flagged_claims": flagged,
                    "excess_total": max(0, overflow),
                },
            )

    sh = _to_plain(sh_table.get_item(Key={"shelter_id": shelter_id}).get("Item"))
    if not sh or item_type not in sh.get("needed_items", {}):
        return _response(404, {"error": "Shelter or item_type not found."})

    sh_table.update_item(
        Key={"shelter_id": shelter_id},
        UpdateExpression="SET needed_items.#it.requested_qty = :rq",
        ExpressionAttributeNames={"#it": item_type},
        ExpressionAttributeValues={":rq": new_requested},
    )
    all_claims = _to_plain(cl_table.scan().get("Items", []))

    def upd_ddb(cid, st, prev, ex, note, t):
        cl_table.update_item(
            Key={"claim_id": cid},
            UpdateExpression="SET #st = :st, previous_status = :prev, excess_qty = :ex, adjustment_note = :n, updated_at = :ts",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={":st": st, ":prev": prev, ":ex": ex, ":n": note, ":ts": t},
        )

    flagged, overflow = apply_excess_logic(sh, all_claims, upd_ddb)
    return _response(
        200,
        {
            "message": f"Updated {sh['name']} ({item_type}) need to {new_requested}.",
            "flagged_claims": flagged,
            "excess_total": max(0, overflow),
        },
    )


def lambda_handler(event, context=None):
    method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or "GET"
    ).upper()
    path = (
        event.get("rawPath")
        or event.get("path")
        or "/"
    ).rstrip("/")

    if method == "OPTIONS":
        return _response(200, {"ok": True})

    if method == "GET" and path.endswith("/dashboard"):
        return _get_dashboard()

    if method == "POST" and path.endswith("/reset-demo"):
        return _reset_demo()

    if method == "POST" and path.endswith("/claims"):
        return _create_claim(_parse_body(event))

    if method == "PATCH" and "/claims/" in path:
        claim_id = path.split("/claims/")[1].split("/")[0]
        return _update_claim(claim_id, _parse_body(event))

    if method == "PATCH" and "/shelters/" in path and path.endswith("/needs"):
        shelter_id = path.split("/shelters/")[1].split("/")[0]
        return _update_shelter_need(shelter_id, _parse_body(event))

    return _response(404, {"error": f"Route not found: {method} {path}"})