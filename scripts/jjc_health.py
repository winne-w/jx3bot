"""Local administrative health probe. No role, credential or raw error output."""
import argparse
import json
import sys


def main():
    parser = argparse.ArgumentParser()
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--heartbeat", action="store_true")
    actions.add_argument("--apply-roster", action="store_true",
                         help="apply administrator JSON from stdin")
    args = parser.parse_args()
    try:
        import config
        from pymongo import MongoClient
        from src.services.jx3.tuilan_account_service import apply_roster, read_health
        with MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=3000,
                         socketTimeoutMS=4000) as client:
            db = client.get_default_database()
            if args.apply_roster:
                data = {"applied_revision": apply_roster(db, json.load(sys.stdin))}
            else:
                data = read_health(db, args.heartbeat, legacy=bool(getattr(config, "TICKET", None)))
    except ValueError:
        print("invalid roster or conflicting revision", file=sys.stderr)
        return 2
    except Exception:
        print("health unavailable", file=sys.stderr)
        return 1
    print(json.dumps(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
