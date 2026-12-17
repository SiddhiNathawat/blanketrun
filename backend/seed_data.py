from datetime import datetime, timezone

def now_iso():
    return datetime.now(timezone.utc).isoformat()

def get_seed_data():
    ts = now_iso()
    collection_points = [
        {
            "collection_point_id": "CP-1",
            "name": "Malviya Nagar Community Hall",
            "area": "Malviya Nagar",
            "items": {
                "warm_blankets": {"total_qty": 40, "available_qty": 20, "reserved_qty": 20},
                "winter_jackets": {"total_qty": 30, "available_qty": 18, "reserved_qty": 12},
            },
        },
        {
            "collection_point_id": "CP-2",
            "name": "Vaishali Nagar Youth Center",
            "area": "Vaishali Nagar",
            "items": {
                "warm_blankets": {"total_qty": 25, "available_qty": 25, "reserved_qty": 0},
                "winter_jackets": {"total_qty": 20, "available_qty": 20, "reserved_qty": 0},
            },
        },
    ]

    shelters = [
        {
            "shelter_id": "SH-1",
            "name": "Asha Night Shelter",
            "area": "Station Road",
            "urgency": "high",
            "needed_items": {
                "warm_blankets": {"requested_qty": 25, "fulfilled_qty": 0},
                "winter_jackets": {"requested_qty": 15, "fulfilled_qty": 0},
            },
        },
        {
            "shelter_id": "SH-2",
            "name": "Seva Rain Basera",
            "area": "Bapu Nagar",
            "urgency": "medium",
            "needed_items": {
                "warm_blankets": {"requested_qty": 15, "fulfilled_qty": 0},
                "winter_jackets": {"requested_qty": 10, "fulfilled_qty": 0},
            },
        },
        {
            "shelter_id": "SH-3",
            "name": "Kiran Winter Refuge",
            "area": "Mansarovar",
            "urgency": "low",
            "needed_items": {
                "warm_blankets": {"requested_qty": 10, "fulfilled_qty": 0},
                "winter_jackets": {"requested_qty": 8, "fulfilled_qty": 0},
            },
        },
    ]

    claims = [
        {
            "claim_id": "CLM-101",
            "volunteer_name": "Riddhi",
            "collection_point_id": "CP-1",
            "shelter_id": "SH-1",
            "item_type": "warm_blankets",
            "quantity": 20,
            "status": "PICKED_UP",
            "previous_status": "PICKED_UP",
            "excess_qty": 0,
            "adjustment_note": "",
            "updated_at": ts,
        },
        {
            "claim_id": "CLM-102",
            "volunteer_name": "Siddhi",
            "collection_point_id": "CP-1",
            "shelter_id": "SH-2",
            "item_type": "winter_jackets",
            "quantity": 12,
            "status": "CLAIMED",
            "previous_status": "CLAIMED",
            "excess_qty": 0,
            "adjustment_note": "",
            "updated_at": ts,
        },
    ]

    return collection_points, shelters, claims