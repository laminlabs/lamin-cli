import argparse
import json
import sys

import lamindb_setup as ln_setup

if __name__ == "__main__":
    from lamindb_setup.io import (
        compare_record_counts,
        count_instance_records,
        import_db,
    )

    parser = argparse.ArgumentParser()
    parser.add_argument("--instance-name", required=True)
    parser.add_argument("--export-dir", required=True)
    parser.add_argument("--modules", required=True)
    parser.add_argument("--original-counts", required=True)
    args = parser.parse_args()

    instance_name = args.instance_name
    export_dir = args.export_dir
    modules_without_lamindb = {m for m in args.modules.split(",") if m}
    modules_complete = modules_without_lamindb.copy()
    modules_complete.add("lamindb")

    ln_setup.init(
        storage=f"{instance_name}-clone", modules=f"{','.join(modules_without_lamindb)}"
    )

    import_db(
        module_names=list(modules_complete), input_dir=export_dir, if_exists="replace"
    )

    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("PRAGMA wal_checkpoint(FULL)")

    clone_counts = count_instance_records()
    original_counts = json.loads(args.original_counts)
    mismatches = compare_record_counts(original_counts, clone_counts)
    if mismatches:
        print(json.dumps(mismatches), file=sys.stderr)
        sys.exit(1)

    from django.db import connections

    connections.close_all()
