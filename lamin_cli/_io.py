from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import lamindb_setup as ln_setup

from lamin_cli.clone._clone_verification import (
    _count_instance_records,
)

if os.environ.get("NO_RICH"):
    import click as click
else:
    import rich_click as click


@click.group()
def io():
    """Transfer, import, and export data.

    Use `lamin io sync` to sync objects to the current database:

    ```
    lamin io sync https://lamin.ai/laminlabs/lamindata/record/UrcIKR8v0ywim0pE
    lamin io sync https://lamin.ai/laminlabs/lamindata/record/UrcIKR8v0ywim0pE --depth 1
    lamin io sync https://lamin.ai/laminlabs/lamindata/record/UrcIKR8v0ywim0pE --depth 1 --limit none
    lamin io sync record --uid UrcIKR8v0ywim0pE --from laminlabs/lamindata
    lamin io sync artifact --key example_datasets/mini_immuno/dataset1.h5ad --from laminlabs/lamindata
    ```

    → Guide: {doc}`transfer` → Py/R alternative: {func}`~lamindb.core.sync`

    Use `lamin io snapshot` to create an SQLite snapshot of the current database.
    The snapshot includes the `all` space only (`space_id=1`):

    ```
    lamin io snapshot
    ```

    Use `lamin io importdb` to import data from parquet files:

    ```
    lamin io importdb --input-dir path/to/parquet/files
    ```

    Use `lamin io exportdb` to export data to parquet files.
    The export includes the `all` space only (`space_id=1`):

    ```
    lamin io exportdb --output-dir path/to/parquet/files
    ```
    """


def _parse_sync_limit(ctx, param, value: str | int | None) -> int | None:
    """'none' transfers every record. Otherwise an integer >= 0."""
    if value is None or (isinstance(value, str) and value.lower() == "none"):
        return None
    if isinstance(value, bool):
        raise click.BadParameter(
            "must be an integer >= 0 or 'none'.", ctx=ctx, param=param
        )
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise click.BadParameter(
            "must be an integer >= 0 or 'none'.", ctx=ctx, param=param
        ) from exc
    if parsed < 0:
        raise click.BadParameter(
            "must be an integer >= 0 or 'none'.", ctx=ctx, param=param
        )
    return parsed


@io.command("sync")
@click.argument("entity", type=str, required=False)
@click.option("--uid", help="The uid for the entity.")
@click.option("--key", help="The key for the entity (artifact, transform, collection).")
@click.option(
    "--name", help="The name for the entity (record, project, ulabel, branch)."
)
@click.option(
    "--from",
    "source",
    type=str,
    default=None,
    help="Source instance slug. Not needed when `entity` is a LaminDB URL.",
)
@click.option(
    "--depth",
    type=click.IntRange(0),
    default=0,
    show_default=True,
    help=(
        "How many levels of records under a type to transfer. "
        "0 transfers only this object. Applies to record, feature, schema, "
        "project, ulabel, and reference."
    ),
)
@click.option(
    "--transfer",
    "transfer_mode",
    type=click.Choice(
        ["sqlrecord", "notes", "annotations"]
    ),  # lamindb.base.types.TransferMode
    default=None,
    help="What to copy: `sqlrecord`, `notes`, or `annotations`. Omit to use the registry default.",
)
@click.option(
    "--limit",
    # 20 matches lamindb.models.query_manager.SEARCH_QUERY_DEFAULT_LIMIT.
    type=str,
    default="20",
    show_default=True,
    callback=_parse_sync_limit,
    help=(
        "Maximum number of records to transfer at each type level when --depth "
        "is greater than 0. The most recent records are kept. "
        "Pass 'none' to transfer every record. Same default as "
        "to_dataframe() and search()."
    ),
)
def sync(
    entity: str | None = None,
    uid: str | None = None,
    key: str | None = None,
    name: str | None = None,
    source: str | None = None,
    depth: int = 0,
    transfer_mode: str | None = None,
    limit: int | None = 20,
) -> None:
    """Sync an object to the current database."""
    from lamin_cli._transfer import transfer as transfer_

    return transfer_(
        entity,
        uid=uid,
        key=key,
        name=name,
        source=source,
        depth=depth,
        transfer=transfer_mode,
        limit=limit,
    )


# fmt: off
@io.command("snapshot")
@click.option("--upload/--no-upload", is_flag=True, help="Whether to upload the snapshot.", default=True)
@click.option("--track/--no-track", is_flag=True, help="Whether to track snapshot generation.", default=True)
# fmt: on
def snapshot(upload: bool, track: bool) -> None:
    # An. "SQLite" starts with an "ess" sound, so the article is "an SQLite snapshot."
    """Create an SQLite snapshot of the current database.

    Only the `all` space (`space_id=1`) is included. Other spaces are left out
    so restricted records are not published. A warning is printed when the
    instance has any.
    """
    from lamindb_setup.io import export_db
    if not ln_setup.settings.is_configured:
        raise click.ClickException(
            "Not connected to an instance. Please run: lamin connect account/name"
        )

    instance_owner = ln_setup.settings.instance.owner
    instance_name = ln_setup.settings.instance.name

    ln_setup.connect(f"{instance_owner}/{instance_name}")

    import lamindb as ln

    # Same default as export_db: count only the `all` space so verification matches.
    original_counts = _count_instance_records()

    modules_without_lamindb = ln_setup.settings.instance.modules
    modules_complete = modules_without_lamindb.copy()
    modules_complete.add("lamindb")


    with tempfile.TemporaryDirectory() as export_dir:
        if track:
            ln.track("o39ljgTzvFew", key="__lamin_io_snapshot__.py")
        export_db(module_names=modules_complete, output_dir=export_dir)
        if track:
            ln.finish()

        script_path = (
            Path(__file__).parent / "clone" / "create_sqlite_clone_and_import_db.py"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(script_path),
                "--instance-name",
                instance_name,
                "--export-dir",
                export_dir,
                "--modules",
                ",".join(modules_without_lamindb),
                "--original-counts",
                json.dumps(original_counts),
            ],
            check=False,
            stderr=subprocess.PIPE,
            text=True,
            cwd=Path.cwd(),
        )
        if result.returncode != 0:
            try:
                mismatches = json.loads(result.stderr.strip())
                error_msg = "Record count mismatch detected:\n" + "\n".join(
                    [f"  {table}: original={orig}, clone={clone}"
                    for table, (orig, clone) in mismatches.items()]
                )
                raise click.ClickException(error_msg)
            except (json.JSONDecodeError, AttributeError, ValueError, TypeError):
                raise click.ClickException(f"Clone verification failed:\n{result.stderr}") from None


        ln_setup.connect(f"{instance_owner}/{instance_name}")
        if upload:
            ln_setup.core.upload_sqlite_clone(
                local_sqlite_path=f"{instance_name}-clone/.lamindb/lamin.db",
                compress=True,
            )

        ln_setup.disconnect()


# fmt: off
@io.command("exportdb")
@click.option("--modules", type=str, default=None, help="Comma-separated list of modules to export (e.g., 'lamindb,bionty').",)
@click.option("--output-dir", type=str, help="Output directory for exported parquet files.")
@click.option("--max-workers", type=int, default=8, help="Number of parallel workers.")
@click.option("--chunk-size", type=int, default=500_000, help="Number of rows per chunk for large tables.")
# fmt: on
def exportdb(modules: str | None, output_dir: str, max_workers: int, chunk_size: int):
    """Export registries to parquet files.

    Only the `all` space (`space_id=1`) is included.
    """
    from lamindb_setup.io import export_db
    if not ln_setup.settings.is_configured:
        raise click.ClickException(
            "Not connected to an instance. Please run: lamin connect account/name"
        )

    module_list = modules.split(",") if modules else None
    export_db(
        module_names=module_list,
        output_dir=output_dir,
        max_workers=max_workers,
        chunk_size=chunk_size,
    )


# fmt: off
@io.command("importdb")
@click.option("--modules", type=str, default=None, help="Comma-separated list of modules to import (e.g., 'lamindb,bionty').")
@click.option("--input-dir", type=str, help="Input directory containing exported parquet files.")
@click.option("--if-exists", type=click.Choice(["fail", "replace", "append"]), default="replace", help="How to handle existing data.")
# fmt: on
def importdb(modules: str | None, input_dir: str, if_exists: str):
    """Import registries from parquet files."""
    from lamindb_setup.io import import_db
    if not ln_setup.settings.is_configured:
        raise click.ClickException(
            "Not connected to an instance. Please run: lamin connect account/name"
        )

    module_list = modules.split(",") if modules else None
    import_db(
        module_names=module_list,
        input_dir=input_dir,
        if_exists=if_exists,
    )
