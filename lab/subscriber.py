"""Provision a subscriber in the Open5GS MongoDB (same document shape as open5gs-dbctl).

    python3 lab/subscriber.py <imsi> <k> <opc> <amf> <dnn> [mongodb_uri]
"""
import sys

from pymongo import MongoClient


def provision(imsi, k, opc, amf, dnn, uri="mongodb://127.0.0.1/open5gs"):
    ambr = {"downlink": {"value": 1, "unit": 3}, "uplink": {"value": 1, "unit": 3}}
    doc = {
        "imsi": imsi, "msisdn": [], "imeisv": [], "mme_host": [], "mme_realm": [], "purge_flag": [],
        "security": {"k": k, "op": None, "opc": opc, "amf": amf, "sqn": 97},
        "ambr": ambr,
        "slice": [{"sst": 1, "default_indicator": True, "session": [{
            "name": dnn, "type": 3,
            "qos": {"index": 9, "arp": {"priority_level": 8, "pre_emption_capability": 1, "pre_emption_vulnerability": 1}},
            "ambr": ambr, "pcc_rule": []}]}],
        "access_restriction_data": 32, "subscriber_status": 0, "operator_determined_barring": 0,
        "network_access_mode": 0, "subscribed_rau_tau_timer": 12, "__v": 0,
    }
    db = MongoClient(uri, serverSelectionTimeoutMS=5000).get_default_database()
    db.subscribers.replace_one({"imsi": imsi}, doc, upsert=True)
    return db.subscribers.count_documents({"imsi": imsi})


if __name__ == "__main__":
    print(provision(*sys.argv[1:6], *(sys.argv[6:7] or [])))
