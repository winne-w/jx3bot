"""Local administrative health probe. No role, credential or raw error output."""
import argparse
import json
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--heartbeat", action="store_true")
    args = parser.parse_args()
    try:
        import config
        from pymongo import MongoClient
        from src.services.jx3.tuilan_account_service import read_health
        with MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=3000,
                         socketTimeoutMS=4000) as client:
            data = read_health(client.get_default_database(), args.heartbeat,
                               legacy=bool(getattr(config, "TICKET", None)))
    except Exception:
        print("health unavailable", file=sys.stderr)
        return 1
    print(json.dumps(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
