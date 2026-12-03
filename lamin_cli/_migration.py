from __future__ import annotations

import os

if os.environ.get("NO_RICH"):
    import click as click
else:
    import rich_click as click


# keep this docstring in sync with lamindb_setup.migrate
@click.group()
def migrate():
    """Manage migrations of the SQL database."""


@migrate.command("create")
def create():
    """Create a new migration."""
    from lamindb_setup._migrate import migrate

    return migrate.create()


@migrate.command("deploy")
@click.option("--package-name", type=str, default=None)
@click.option("--number", type=str, default=None)
def deploy(package_name: str | None = None, number: str | None = None):
    """Deploy migrations."""
    from lamindb_setup._migrate import migrate

    return migrate.deploy(package_name=package_name, number=number)


@migrate.command("squash")
@click.option("--package-name", type=str, default=None)
@click.option("--end-number", type=str, default=None)
@click.option("--start-number", type=str, default=None)
def squash(
    package_name: str | None,
    end_number: str | None,
    start_number: str | None,
):
    """Squash migrations."""
    from lamindb_setup._migrate import migrate

    return migrate.squash(
        package_name=package_name,
        migration_nr=end_number,
        start_migration_nr=start_number,
    )
