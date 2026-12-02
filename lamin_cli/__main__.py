from __future__ import annotations

import inspect
import os
import sys
import warnings
from collections import OrderedDict
from functools import wraps
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import lamindb_setup as ln_setup
from lamindb_setup import disconnect as disconnect_
from lamindb_setup import logger
from lamindb_setup._connect_instance import _connect_cli as connect_
from lamindb_setup._init_instance import (
    DEFAULT_STORAGE_PATH,
    DOC_DB,
    DOC_INSTANCE_NAME,
    DOC_MODULES,
    DOC_STORAGE_ARG,
)

from lamin_cli import init as init_
from lamin_cli import login as login_
from lamin_cli import logout as logout_
from lamin_cli import save as save_

from .urls import decompose_url

if TYPE_CHECKING:
    from collections.abc import Mapping

COMMAND_GROUPS = {
    "lamin": [
        {
            "name": "Configure your environment",
            "commands": ["connect", "info", "init", "disconnect"],
        },
        {
            "name": "Save, load, create & delete",
            "commands": ["save", "load", "create", "delete"],
        },
        {
            "name": "Describe, update, annotate & list",
            "commands": ["describe", "annotate", "update", "get", "list"],
        },
        {
            "name": "Manage changes",
            "commands": ["switch", "merge"],
        },
        {
            "name": "Manage schemas",
            "commands": ["evolve"],
        },
        {
            "name": "Track agents & shell scripts",
            "commands": ["track", "finish"],
        },
        {
            "name": "Administer",
            "commands": ["settings", "migrate", "io", "integrations"],
        },
        {
            "name": "Authenticate",
            "commands": [
                "login",
                "logout",
            ],
        },
        {
            "name": "Experimental",
            "commands": ["run", "hub"],
        },
    ]
}

# https://github.com/ewels/rich-click/issues/19
# Otherwise rich-click takes over the formatting.
if os.environ.get("NO_RICH"):
    import click as click
    from lamindb_setup.errors import (
        ApiKeyError,
        ConnectWithinDevDirError,
        CurrentInstanceNotConfigured,
        NoReadAccess,
        NoWriteAccess,
    )

    class OrderedExceptionHandlingGroup(click.Group):
        """Overwrites list_commands to return commands in order of definition."""

        def __init__(
            self,
            name: str | None = None,
            commands: Mapping[str, click.Command] | None = None,
            **kwargs,
        ):
            super().__init__(name, commands, **kwargs)
            self.commands = commands or OrderedDict()

        def invoke(self, ctx: click.Context):
            try:
                return super().invoke(ctx)
            except (
                ApiKeyError,
                ConnectWithinDevDirError,
                CurrentInstanceNotConfigured,
                NoReadAccess,
                NoWriteAccess,
            ) as e:
                raise click.ClickException(str(e)) from None

        def list_commands(self, ctx: click.Context) -> Mapping[str, click.Command]:
            return self.commands

    lamin_group_decorator = click.group(cls=OrderedExceptionHandlingGroup)

else:
    import rich_click as click
    from lamindb_setup.errors import (
        ApiKeyError,
        ConnectWithinDevDirError,
        CurrentInstanceNotConfigured,
        NoReadAccess,
        NoWriteAccess,
    )

    class OrderedRichExceptionHandlingGroup(click.RichGroup):
        def invoke(self, ctx: click.Context):
            try:
                return super().invoke(ctx)
            except (
                ApiKeyError,
                ConnectWithinDevDirError,
                CurrentInstanceNotConfigured,
                NoReadAccess,
                NoWriteAccess,
            ) as e:
                raise click.ClickException(str(e)) from None

    def lamin_group_decorator(f):
        @click.rich_config(
            help_config=click.RichHelpConfiguration(
                command_groups=COMMAND_GROUPS,
                style_commands_table_column_width_ratio=(1, 10),
            )
        )
        @click.group(cls=OrderedRichExceptionHandlingGroup)
        @wraps(f)
        def wrapper(*args, **kwargs):
            return f(*args, **kwargs)

        return wrapper


from lamindb_setup._silence_loggers import silence_loggers

from lamin_cli._io import io
from lamin_cli._migration import migrate
from lamin_cli._settings import settings
from lamin_cli.evolve import evolve
from lamin_cli.hub import hub

if TYPE_CHECKING:
    from click import Command, Context

try:
    lamindb_version = version("lamindb-core")
except PackageNotFoundError:
    lamindb_version = "lamindb-core installation not found"


def _print_skill_version(ctx: Context, param: click.Parameter, value: bool) -> None:
    if not value or ctx.resilient_parsing:
        return
    try:
        import lamindb
    except Exception as error:
        raise click.ClickException("lamindb is not installed") from error
    skill_version = getattr(lamindb, "__skill_version__", None)
    if skill_version is None or not str(skill_version).strip():
        raise click.ClickException(
            "This LaminDB installation does not export a skill version."
        )
    click.echo(str(skill_version).strip())
    ctx.exit()


@lamin_group_decorator
@click.version_option(version=lamindb_version, prog_name="lamindb-core")
@click.option(
    "--skill-version",
    is_flag=True,
    is_eager=True,
    expose_value=False,
    callback=_print_skill_version,
    help="Print the packaged LaminDB skill version and exit.",
)
def main():
    """Manage data with LaminDB instances.

    :::{dropdown} How do I enable shell autocompletion?

    On MacOS, enable shell autocompletion by adding the following to your `~/.zshrc`:

    ```bash
    autoload -Uz compinit && compinit
    eval "$(_LAMIN_COMPLETE=zsh_source lamin)"
    ```

    :::
    """
    silence_loggers()


@main.command()
@click.argument("user", type=str, default=None, required=False)
@click.option("--key", type=str, default=None, hidden=True, help="The legacy API key.")
def login(user: str, key: str | None):
    # note that the docstring needs to be synced with ln.setup.login()
    """Log into the hub.

    `lamin login` prompts for your API key unless you set it via environment variable `LAMIN_API_KEY`.

    You can create your API key in your hub account settings at [lamin.ai/settings](https://lamin.ai/settings).

    After authenticating once, you can re-authenticate and switch between accounts via `lamin login myhandle`.

    → Python/R alternative: {func}`~lamindb.setup.login`
    """
    return login_(user, key=key)


@main.command()
def logout():
    """Log out of the hub."""
    return logout_()


def schema_to_modules_callback(ctx, param, value):
    if param.name == "schema" and value is not None:
        warnings.warn(
            "The --schema option is deprecated and will be removed in a future version."
            " Please use --modules instead.",
            DeprecationWarning,
            stacklevel=2,
        )
    return value


# fmt: off
@main.command()
@click.option("--storage", type=str, default=DEFAULT_STORAGE_PATH, help=DOC_STORAGE_ARG)
@click.option("--name", type=str, default=None, help=DOC_INSTANCE_NAME)
@click.option("--db", type=str, default=None, help=DOC_DB)
@click.option("--modules", type=str, default=None, help=DOC_MODULES)
# fmt: on
def init(
    storage: str,
    name: str | None,
    db: str | None,
    modules: str | None,
):
    """Initialize a database in the current directory.

    Create a new development directory for your source code and `cd` into it:

    ```
    mkdir mydata && cd mydata
    ```

    Initialize a local SQLite database in that directory:

    ```
    lamin init
    lamin init --modules bionty
    lamin init --modules bionty,pertdb
    ```

    Initialize a SQLite database that's hosted on S3 along with all files managed by the LaminDB instance:

    ```
    lamin init --storage s3://my-bucket
    lamin init --storage gs://my-bucket
    ```

    Initialize a PostgresSQL database with a storage location on S3:

    ```
    lamin init --storage s3://my-bucket --db "postgresql://user:password@host:port/database"
    ```

    → Python/R alternative: {func}`~lamindb.setup.init`
    """
    return init_(storage=storage, db=db, modules=modules, name=name)


# fmt: off
@main.command()
@click.argument("instance", type=str)
@click.option("--here", is_flag=True, default=False, help="Connect in the current directory without changing the global default instance.")
@click.option("--use-proxy-db", is_flag=True, help="Use the proxy database connection specified in the hub.")
# fmt: on
def connect(instance: str, here: bool, use_proxy_db: bool):
    """Set the default database for this directory.

    This command updates your local configuration to target the specified instance:
    all subsequent CLI commands and Python/R sessions will auto-connect to this instance.

    You can pass a slug (`account/name`) or URL (`https://lamin.ai/account/name`).
    Pass `--use-proxy-db` to connect through the database proxy specified in the hub.

    ```
    # set a default database for the current directory (recommended)
    lamin connect laminlabs/cellxgene --here
    # set a default database for the entire home directory
    lamin connect laminlabs/cellxgene
    # use a URL instead of a slug
    lamin connect https://lamin.ai/laminlabs/cellxgene
    # connect through the database proxy specified in the hub
    lamin connect laminlabs/cellxgene --use-proxy-db
    ```

    → Python/R alternative: create a database object via {class}`~lamindb.DB` or set the default database of your Python/R session via {func}`~lamindb.connect`
    """
    return connect_(instance, here=here, use_proxy_db=use_proxy_db)


@main.command()
@click.option("--here", is_flag=True, default=False, help="Disconnect local directory context without changing the global default instance.")
def disconnect(here: bool):
    """Unset the default database for this directory.

    - With `--here`, it clears the default database for the current directory.
    - Without `--here`, it clears the default database for the entire home directory.

    For example:

    ```
    lamin disconnect --here
    lamin disconnect
    ```

    → Python/R alternative: {func}`~lamindb.setup.disconnect`
    """
    return disconnect_(here=here)


# fmt: off
@main.command()
@click.argument("registry", type=click.Choice(["branch", "project"]))
@click.argument("name", type=str, required=False)
# below is deprecated, for backward compatibility
@click.option("--name", "name_opt", type=str, default=None, hidden=True, help="A name.")
# fmt: on
def create(
    registry: Literal["branch", "project"],
    name: str | None,
    name_opt: str | None,
):
    """Create an object.

    Currently only supports creating branches and projects.

    Use `lamin save` to create artifacts, transforms, and records.

    Examples:

    ```
    lamin create branch my_branch
    lamin create project my_project
    ```

    → Python/R alternative: {class}`~lamindb.Branch` and {class}`~lamindb.Project`.
    """
    resolved_name = name if name is not None else name_opt
    if resolved_name is None:
        raise click.UsageError(
            "Specify a name. Examples: lamin create branch my_branch, lamin create project my_project"
        )
    if name_opt is not None:
        warnings.warn(
            "lamin create --name is deprecated; use 'lamin create <registry> <name>' instead, e.g. lamin create branch my_branch.",
            DeprecationWarning,
            stacklevel=2,
        )

    if registry == "branch":
        if ln_setup.settings.instance.is_managed_by_hub:
            from lamin_cli.hub import create_branch

            branch_data = create_branch(name=resolved_name)
            created_name = str(branch_data.get("name", resolved_name))
        else:
            from lamindb import Branch

            created_name = Branch(name=resolved_name).save().name
    elif registry == "project":
        from lamindb import Project

        created_name = Project(name=resolved_name).save().name
    else:
        raise NotImplementedError(f"Creating {registry} object is not implemented.")

    logger.important(f"created {registry}: {created_name}")


# fmt: off
@main.command(name="list")
@click.argument("registry", type=str)
@click.option(
    "--limit",
    type=click.IntRange(1),
    default=20,
    show_default=True,
    help="Maximum number of rows to display.",
)
# fmt: on
def list_(registry: Literal["branch", "space"], limit: int):
    """List objects.

    For example:

    ```
    lamin list branch
    lamin list space
    ```

    → Python/R alternative: {meth}`~lamindb.Branch.to_dataframe()`
    """
    assert registry in {"branch", "space"}, "Currently only supports listing branches and spaces."

    if registry == "branch":
        if ln_setup.settings.instance.is_managed_by_hub:
            from lamin_cli.hub import list_branches

            list_branches(limit=limit)
        else:
            from lamindb import Branch

            print(Branch.to_dataframe(limit=limit))
    else:
        from lamindb import Space

        print(Space.to_dataframe(limit=limit))


# fmt: off
@main.command()
@click.argument("target", type=str, nargs=-1, required=False)  # TODO: remove nargs=-1 once deprecated form is removed
@click.option("--space", is_flag=True, default=False, help="Switch space instead of branch.")
@click.option("--branch", is_flag=True, default=False, hidden=True)  # backward compat, no effect
@click.option("-c", "--create", is_flag=True, default=False, help="Create branch if it does not exist.")
# fmt: on
def switch(
    target: tuple[str, ...],
    space: bool = False,
    branch: bool = False,  # backward compat, no effect
    create: bool = False,
):
    """Switch between branches.

    Python/R sessions and CLI commands use the current default branch. Switch it:

    ```
    lamin switch my_branch  # pass a name or uid of the target branch
    ```

    To create and switch in one step, pass `-c` or `--create`:

    ```
    lamin switch -c my_branch
    ```

    To annotate the current branch with a `README.md`, run:

    ```
    lamin annotate branch --readme README.md
    ```

    To comment on the current branch, run:

    ```
    lamin annotate branch --comment "I think we should revisit this, tomorrow, WDYT?"
    ```

    To switch to a target space, pass `--space`:

    ```
    lamin switch --space my_space
    ```

    Find more info in the {class}`~lamindb.Branch` and {class}`~lamindb.Space` documents.

    → Python/R alternative: {attr}`~lamindb.setup.core.SetupSettings.branch` and {attr}`~lamindb.setup.core.SetupSettings.space`
    """
    def _switch_target(target_name: str | None, *, switch_space: bool) -> None:
        if not switch_space and ln_setup.settings.instance.is_managed_by_hub:
            from lamin_cli.hub import switch_branch

            switch_branch(target_name, create=create)
            return

        from lamindb_setup import switch as switch_

        try:
            switch_(target_name, space=switch_space, create=create)
        except Exception as e:
            if e.__class__.__name__ in {
                "ObjectDoesNotExist",
                "DoesNotExist",
                "BranchAlreadyExists",
                "ValueError",
            }:
                raise click.ClickException(str(e)) from e
            raise

    # Backward compatibility: lamin switch branch X / lamin switch space Y (deprecated, hidden from help)
    if len(target) == 2 and target[0] in ("branch", "space"):
        kind, name = target[0], target[1]
        logger.warn(
            f"'lamin switch {kind} <name>' is deprecated and will be removed in a future version. "
            f"Use 'lamin switch {name}' for branches or 'lamin switch --space {name}' for spaces instead.",        )
        _switch_target(name, switch_space=(kind == "space"))
        return

    # Normal usage: single target (or none)
    if len(target) > 1:
        raise click.ClickException("Too many arguments. Use 'lamin switch <target>' or 'lamin switch --space <space>'.")
    target_str = target[0] if len(target) == 1 else None
    _switch_target(target_str, switch_space=space)


# fmt: off
@main.command()
@click.argument("branch", type=str, required=True)
# fmt: on
def merge(branch: str):
    """Merge a branch into the current branch.

    Pass the `name` or `uid` of the source branch to merge into the current branch.

    All `SQLRecord` objects that have `branch_id` equal to the source branch's id
    are updated to the current branch's id. Example:

    ```
    lamin switch main  # switch to the main branch
    lamin merge my_branch  # after this all objects on my_branch will be on main
    ```

    Find more info in the {class}`~lamindb.Branch` document.

    → Python/R alternative: {func}`~lamindb.setup.merge`
    """
    from lamindb_setup import merge as merge_

    try:
        merge_(branch)
    except Exception as e:
        if e.__class__.__name__ in {"ObjectDoesNotExist", "DoesNotExist"}:
            raise click.ClickException(str(e)) from e
        raise


@main.command()
@click.option("--schema", is_flag=True, help="View database schema via Django plugin.")
def info(schema: bool):
    """Show info about the database, branch, space, and user.

    Manage settings via [lamin settings](https://docs.lamin.ai/cli#settings).

    → Python/R alternative: {func}`~lamindb.setup.settings`
    """
    if schema:
        from lamindb_setup._schema import view

        click.echo("Open in browser: http://127.0.0.1:8000/schema/")
        return view()
    else:
        from lamindb_setup import settings as settings_

        click.echo(settings_)


# fmt: off
@main.command()
# entity can be a registry or an object in the registry
@click.argument("entity", type=str)
@click.option("--name", type=str, default=None)
@click.option("--uid", type=str, default=None)
@click.option("--slug", type=str, default=None, hidden=True, help="Deprecated: instance slug. Pass slug as positional argument instead.")
@click.option("--key", type=str, default=None, help="The key for the entity (artifact, transform).")
@click.option("--permanent", is_flag=True, default=None, help="Permanently delete the entity where applicable, e.g., for artifact, transform, collection.")
@click.option("--force", is_flag=True, default=False, help="Do not ask for confirmation (only relevant for instance).")
# fmt: on
def delete(entity: str, name: str | None = None, uid: str | None = None, key: str | None = None, slug: str | None = None, permanent: bool | None = None, force: bool = False):
    """Delete an object.

    ```
    # via --key or --name
    lamin delete artifact --key mydatasets/mytable.parquet
    lamin delete transform --key myanalyses/analysis.ipynb
    lamin delete branch --name my_branch
    lamin delete project --name my_project
    # via --uid
    lamin delete artifact --uid e2G7k9EVul4JbfsE
    lamin delete transform --uid Vul4JbfsEYAy5
    # via URL
    lamin delete https://lamin.ai/account/db/artifact/e2G7k9EVul4JbfsE
    ```

    To permanently delete an object, pass `--permanent`.

    To delete the entire database (will ask for confirmation):

    ```
    lamin delete account/name
    ```

    → Python/R alternative: {meth}`~lamindb.models.SQLRecord.delete` and {func}`~lamindb.setup.delete`
    """
    from lamin_cli._delete import delete as delete_

    if slug is not None:
        logger.warning(
            "'--slug' is deprecated and will be removed in a future release. "
            "Pass the instance slug as the positional argument instead, "
            "e.g. `lamin delete account/name`."
        )
        # Backward compatibility for: lamin delete instance --slug account/name
        if entity == "instance":
            entity = slug

    return delete_(entity=entity, name=name, uid=uid, key=key, permanent=permanent, force=force)


@main.command()
# entity can be a registry or an object in the registry
@click.argument("entity", type=str, required=False)
@click.option("--uid", help="The uid for the entity.")
@click.option("--key", help="The key for the entity.")
@click.option(
    "--with-env", is_flag=True, help="Also return the environment for a tranform."
)
@click.option(
    "--batch-size",
    type=int,
    default=None,
    help="Number of files transferred in parallel when loading artifact or collection folders (default 128). Reducing to 20 or lower can help with network errors.",
)
@click.option(
    "--store-kwargs",
    type=str,
    default=None,
    help='Fine-grained settings for artifact or collection downloads as a JSON object (normally not needed), e.g. \'{"batch_size": 20}\'.',
)
def load(entity: str | None = None, uid: str | None = None, key: str | None = None, with_env: bool = False, batch_size: int | None = None, store_kwargs: str | None = None):
    """Sync a file/folder into a local cache (artifacts) or development directory (transforms, records).

    Pass an entity or a `--key`. For example:

    ```
    # artifacts & transforms via --key
    lamin load --key mydatasets/mytable.parquet
    lamin load --key analysis.ipynb
    lamin load --key myanalyses/analysis.ipynb --with-env
    # notes via name and topic/type hierarchy
    lamin load README.md
    lamin load My-topic/my-note.md
    # anything via URL
    lamin load https://lamin.ai/account/instance/artifact/e2G7k9EVul4JbfsE
    # anything via registry and --uid
    lamin load artifact --uid e2G7k9EVul4JbfsE
    lamin load transform --uid Vul4JbfsEYAy5
    ```

    Pass `--batch-size` to control parallel file transfers when loading artifact or collection folders (default 128). Reducing to 20 or lower can help with network errors:

    ```
    lamin load --key mydatasets/myfolder --batch-size 20
    ```

    Pass `--store-kwargs` as a JSON object for fine-grained artifact or collection download settings (normally not needed):

    ```
    lamin load --key mydatasets/mytable.parquet --store-kwargs '{"batch_size": 20}'
    ```

    → Python/R alternative: {func}`~lamindb.Artifact.load`, no equivalent for transforms
    """
    from lamin_cli._load import load as load_
    from lamin_cli._notes import parse_note_target
    if entity is not None:
        if uid is None and key is None and entity == "README.md":
            return load_(entity=None, uid=uid, key="README.md", with_env=with_env, store_kwargs=store_kwargs, batch_size=batch_size)
        if uid is None and key is None and parse_note_target(entity) is not None:
            return load_(entity, uid=uid, key=key, with_env=with_env, store_kwargs=store_kwargs, batch_size=batch_size)
        is_slug = entity.count("/") == 1
        if is_slug:
            from lamindb_setup._connect_instance import _connect_cli
            # for backward compat
            return _connect_cli(entity)
    return load_(entity, uid=uid, key=key, with_env=with_env, store_kwargs=store_kwargs, batch_size=batch_size)


DESCRIBE_ENTITIES_KEY = {"artifact", "transform", "collection"}
DESCRIBE_ENTITIES_NAME = {"record", "project", "ulabel", "branch"}
DESCRIBE_ENTITIES_UID_ONLY = {"run"}
DESCRIBE_ENTITIES = (
    DESCRIBE_ENTITIES_KEY | DESCRIBE_ENTITIES_NAME | DESCRIBE_ENTITIES_UID_ONLY
)
UPDATE_ENTITIES_KEY = {"artifact", "transform", "collection"}
UPDATE_ENTITIES_NAME = {"project", "branch"}
UPDATE_ENTITIES = UPDATE_ENTITIES_KEY | UPDATE_ENTITIES_NAME
STATUS_FIELD_ENTITIES = {"branch"}
DESCRIPTION_FIELD_ENTITIES = UPDATE_ENTITIES_KEY | {"project"}
BRANCH_STATUSES = ["standalone", "draft", "review", "merged", "closed"]


def _resolve_entity_for_get_update(
    entity: str,
    uid: str | None = None,
    key: str | None = None,
    name: str | None = None,
):
    import lamindb as ln

    from lamin_cli._annotate import _get_obj

    try:
        return _get_obj(entity, key=key, uid=uid, name=name)
    except ln.errors.InvalidArgument as e:
        raise click.ClickException(str(e)) from None


def _complete_path_argument(ctx, param, incomplete: str):
    # Keep `save path` typed as str (needed for cloud URIs) while exposing
    # local filesystem completion metadata to Click shells.
    return click.Path(path_type=Path).shell_complete(ctx, param, incomplete)


def _describe(
    entity: str = "artifact",
    uid: str | None = None,
    key: str | None = None,
    name: str | None = None,
    include: str | None = None,
):
    if entity.startswith("https://") and "lamin" in entity:
        url = entity
        instance, entity, uid = decompose_url(url)
    elif entity not in DESCRIBE_ENTITIES:
        raise SystemExit(
            f"Entity must be a laminhub URL or one of: "
            f"{', '.join(sorted(DESCRIBE_ENTITIES))}"
        )
    else:
        instance = ln_setup.settings.instance.slug

    ln_setup.connect(instance)
    from lamin_cli._delete import get_registry

    registry = get_registry(entity)
    if entity in DESCRIBE_ENTITIES_KEY:
        if uid is None and key is None:
            raise SystemExit(
                f"For entity '{entity}' you must pass --uid or --key"
            )
        record = registry.get(uid) if uid is not None else registry.get(key=key)
    elif entity in DESCRIBE_ENTITIES_NAME:
        if uid is not None:
            record = registry.get(uid)
        elif entity == "branch" and name is None:
            # Default to current branch (like lamin annotate)
            record = ln_setup.settings.branch
        elif name is None:
            raise SystemExit(
                f"For entity '{entity}' you must pass --uid or --name"
            )
        elif entity == "branch":
            record = registry.get(name=name)
        else:
            record = registry.filter(name=name).one()
    else:  # uid-only (run)
        if uid is None:
            raise SystemExit(f"For entity '{entity}' you must pass --uid")
        record = registry.get(uid)

    record.describe(include=include if include == "comments" else None)


@main.command()
# entity can be a registry or an object in the registry
@click.argument("entity", type=str, default="artifact")
@click.option("--uid", help="The uid for the entity.")
@click.option("--key", help="The key for the entity (artifact, transform, collection).")
@click.option("--name", help="The name for the entity (record, project, ulabel, branch).")
@click.option(
    "--include",
    type=click.Choice(["comments"]),
    default=None,
    help="Include additional content (e.g. 'comments' for readme and comment blocks).",
)
def describe(
    entity: str = "artifact",
    uid: str | None = None,
    key: str | None = None,
    name: str | None = None,
    include: str | None = None,
):
    """Describe an object.

    Examples:

    ```
    # via URL
    lamin describe https://lamin.ai/laminlabs/lamin-site-assets/artifact/6sofuDVvTANB0f48
    lamin describe https://lamin.ai/laminlabs/lamin-site-assets/transform/uDVvTANB0f48
    # via --key for artifacts
    lamin describe --key example_datasets/mini_immuno/dataset1.h5ad
    # via registry and one of --uid / --name / --key
    lamin describe artifact --uid e2G7k9EVul4JbfsE
    lamin describe transform --uid Vul4JbfsEYAy5
    lamin describe run --uid 6sofuDVvTANB0f48
    lamin describe record --name "Experiment 1"
    lamin describe project --name "My Project"
    lamin describe ulabel --name "My ULabel"
    lamin describe branch  # defaults to current branch
    lamin describe branch --include comments
    lamin describe branch --name main
    ```

    → Python/R alternative: {meth}`~lamindb.Artifact.describe`
    """
    _describe(entity=entity, uid=uid, key=key, name=name, include=include)


@main.command()
# entity can be a registry or an object in the registry
@click.argument("entity", type=str, default="artifact")
@click.option("--uid", help="The uid for the entity.")
@click.option("--key", help="The key for the entity (artifact, transform, collection).")
@click.option("--name", help="The name for the entity (record, project, ulabel, branch).")
@click.option(
    "--include",
    type=click.Choice(["comments"]),
    default=None,
    help="Include additional content (e.g. 'comments' for readme and comment blocks).",
)
@click.option(
    "--status",
    "status_field",
    is_flag=True,
    default=False,
    help="Read branch status.",
)
@click.option(
    "--description",
    "description_field",
    is_flag=True,
    default=False,
    help="Read the description field.",
)
def get(
    entity: str | None = None,
    uid: str | None = None,
    key: str | None = None,
    name: str | None = None,
    include: str | None = None,
    status_field: bool = False,
    description_field: bool = False,
):
    """Get object metadata.

    If no field flag is passed, this behaves like `lamin describe`.
    If a field flag is passed, it reads that field from the resolved entity.

    Examples:

    ```
    lamin get branch --status                # current branch status
    lamin get branch --name my_branch --status
    lamin get artifact --key my_file.parquet --description
    ```
    """
    if status_field and description_field:
        raise click.ClickException("Pass only one of --status or --description.")
    if include is not None and (status_field or description_field):
        raise click.ClickException(
            "--include can only be used in describe mode (without --status/--description)."
        )

    if status_field:
        if entity is None:
            raise click.ClickException(
                "Pass an entity when reading a field, e.g. 'lamin get branch --status'."
            )
        if entity not in STATUS_FIELD_ENTITIES:
            raise click.ClickException("--status is only supported for entity 'branch'.")
        branch = _resolve_entity_for_get_update(entity, uid=uid, key=key, name=name)
        click.echo(branch.status)
        return

    if description_field:
        if entity is None:
            raise click.ClickException(
                "Pass an entity when reading a field, e.g. 'lamin get artifact --description'."
            )
        if entity not in DESCRIPTION_FIELD_ENTITIES:
            raise click.ClickException(
                "--description is only supported for: artifact, transform, collection, project."
            )
        record = _resolve_entity_for_get_update(entity, uid=uid, key=key, name=name)
        click.echo(record.description)
        return

    _describe(entity=entity or "artifact", uid=uid, key=key, name=name, include=include)


@main.command()
@click.argument(
    "entity", type=click.Choice(["artifact", "transform", "collection", "project", "branch"])
)
@click.option("--uid", help="The uid for the entity.")
@click.option("--key", help="The key for the entity (artifact, transform, collection).")
@click.option("--name", help="The name for the entity (project, branch).")
@click.option(
    "--status",
    type=click.Choice(BRANCH_STATUSES),
    default=None,
    help="Set branch status (branch only).",
)
@click.option(
    "--description",
    type=str,
    default=None,
    help="Set description (artifact, transform, collection, project).",
)
def update(
    entity: Literal["artifact", "transform", "collection", "project", "branch"],
    uid: str | None = None,
    key: str | None = None,
    name: str | None = None,
    status: str | None = None,
    description: str | None = None,
):
    """Update an object.

    Examples:

    ```
    lamin update branch --status review                  # current branch
    lamin update branch --name my_branch --status draft
    lamin update artifact --key my_file.parquet --description "new description"
    lamin update project --name my_project --description "updated project notes"
    ```
    """
    if status is not None and description is not None:
        raise click.ClickException("Pass only one of --status or --description.")
    if status is None and description is None:
        raise click.ClickException("Pass one of: --status or --description.")

    if status is not None and entity != "branch":
        raise click.ClickException("--status is only supported for entity 'branch'.")

    if description is not None and entity not in DESCRIPTION_FIELD_ENTITIES:
        raise click.ClickException(
            "--description is only supported for: artifact, transform, collection, project."
        )

    record = _resolve_entity_for_get_update(entity, uid=uid, key=key, name=name)

    if status is not None:
        record.status = status
        record.save()
        logger.important(f"updated {entity}: status='{status}'")
        return

    record.description = description
    record.save()
    logger.important(f"updated {entity}: description")


@main.command()
@click.argument("path", type=str, shell_complete=_complete_path_argument)
@click.option("--key", type=str, default=None, help="The key of the artifact or transform.")
@click.option("--description", type=str, default=None, help="A description of the artifact or transform.")
@click.option("--kind", type=str, default=None, help="Artifact kind (e.g. 'plan', 'dataset', 'model'). Overrides auto-inferred kind for plan files.")
@click.option("--stem-uid", type=str, default=None, help="The stem uid of the artifact or transform.")
@click.option("--project", type=str, default=None, help="A valid project name or uid.")
@click.option("--space", type=str, default=None, help="A valid space name or uid.")
@click.option("--branch", type=str, default=None, help="A valid branch name or uid.")
@click.option(
    "--registry",
    type=click.Choice(["artifact", "transform", "record", "project"]),
    default=None,
    help="Either 'artifact', 'transform', 'record', or 'project'. If not passed, chooses based on path.",
)
@click.option(
    "--batch-size",
    type=int,
    default=None,
    help="Number of files transferred in parallel when saving artifact folders (default 128). Reducing to 20 or lower can help with network errors.",
)
@click.option(
    "--store-kwargs",
    type=str,
    default=None,
    help='Fine-grained settings for uploads as a JSON object (normally not needed), e.g. \'{"chunksize": 1000000}\'.',
)
def save(
    path: str,
    key: str,
    description: str,
    kind: str,
    stem_uid: str,
    project: str,
    space: str,
    branch: str,
    registry: Literal["artifact", "transform", "record", "project"] | None,
    batch_size: int | None,
    store_kwargs: str | None,
):
    """Save a file or folder as an artifact, transform, record, or project.

    Save a **dataset** or **model** as {class}`~lamindb.Artifact`:

    ```
    lamin save my_table.csv --key my_tables/my_table.csv
    ```

    Pass `--batch-size` to control parallel file transfers when saving artifact folders (default 128). Reducing to 20 or lower can help with network errors:

    ```
    lamin save my_folder --key my_tables --batch-size 20
    ```

    Pass `--store-kwargs` as a JSON object for fine-grained upload settings (normally not needed):

    ```
    lamin save my_table.csv --key my_tables/my_table.csv --store-kwargs '{"chunksize": 1000000}'
    ```

    Save **source code** as {class}`~lamindb.Transform`:

    ```
    lamin save my_script.py --key my_scripts/my_script.py
    ```

    Save a **markdown note** in `Projects/` as {class}`~lamindb.Project`:

    ```
    lamin save Projects/my-project.md
    lamin save Projects/my-type/my-project.md  # `my-type` is an existing project type
    ```

    Save a **markdown note** as {class}`~lamindb.Record`:

    ```
    lamin save my-topic/my-note.md  # resolves `my-topic` as a record page
    ```

    Save a **README** for the entire database:

    ```
    lamin save README.md
    ```

    The `save` command defaults to saving
    `.py`, `.ipynb`, `.R`, `.Rmd`, and `.qmd` files as {class}`~lamindb.Transform`
    and - if ommitting `--key` - `.md` files as {class}`~lamindb.Record` or {class}`~lamindb.Project`.
    You can enforce saving a file as an {class}`~lamindb.Artifact` by passing `--registry artifact`.

    You can pass a project to `--project` to label the artifact by project.
    If you pass a `--space` or `--branch` identifier, you save the artifact in the corresponding {class}`~lamindb.Space` or on the corresponding {class}`~lamindb.Branch`.

    Save an **agent plan** as {class}`~lamindb.Artifact`:

    ```
    lamin save /path/to/.cursor/plans/my_task.plan.md
    lamin save /path/to/.claude/plans/my_task.md
    ```

    ```{dropdown} How are agent plans handled?

    Plan files are detected by suffix `.plan.md` (Cursor) or by being under `.claude/plans/`
    (Claude Code). For such paths, the `key` defaults to `.plans/<filename>`, the artifact `kind`
    is set to `plan`, and the description is taken from the markdown front matter (`name:` and
    `overview:`). The stored artifact contains only the body (the YAML front matter is stripped).

    ```

    **git:** When saving scripts, files will be synced with a git repo if you set:

    ```
    export LAMINDB_SYNC_GIT_REPO=https://github.com/org/repo
    ```

    Also see: {ref}`sync-code-with-git`

    → Python/R alternative: {class}`~lamindb.Artifact` and {class}`~lamindb.Transform`
    """
    if save_(
        path=path,
        key=key,
        description=description,
        kind=kind,
        stem_uid=stem_uid,
        project=project,
        space=space,
        branch=branch,
        registry=registry,
        store_kwargs=store_kwargs,
        batch_size=batch_size,
    ) is not None:
        sys.exit(1)

@main.group(invoke_without_command=True)
@click.pass_context
def track(ctx: click.Context):
    """Track shell script runs and agent sessions.

    To track a **shell script**, add `lamin track` at the beginning of the script:

    ```
    # my_script.sh
    lamin track    # initiate a tracked shell script run
    lamin load --key raw/file1.txt
    # do something
    lamin save processed_file1.txt --key processed/file1.txt
    lamin finish   # mark the tracked run as finished
    ```

    If you run the script, input and output artifacts will be linked:

    ```
    sh my_script.sh
    ```

    The `lamindb` [skill](https://github.com/laminlabs/lamindb/tree/main/lamindb/.agents) ships with the package. After installing `lamindb`, run `uvx library-skills --skill lamindb` so your agent can read it. It will call:

    ```
    lamin track claude   # or: lamin track copilot, lamin track cursor, or lamin track codex
    # work with the agent
    lamin finish
    ```

    The report includes thinking when the agent stored it as readable text; encoded thoughts are omitted.

    :::{dropdown} `lamin track copilot` says it can't find the active session?

    In VS Code, make sure **"Copilot"** is selected — not **"Local"** — in the mode picker below the chat input box. `lamin track copilot` can only see sessions that go through the "Copilot"; sessions run via "Local" aren't visible to it.

    ```{image} https://lamin-site-assets.s3.amazonaws.com/.lamindb/f7Nw4RNYkvlw966d0000.png
    :alt: Copilot mode picker
    :width: 500px
    ```

    :::

    → Python/R alternative: {func}`~lamindb.track` and {func}`~lamindb.finish` for (non-shell) scripts or notebooks
    """
    if ctx.invoked_subcommand is not None:
        return None
    from lamin_cli._context import track as track_
    return track_()


@track.command("claude")
@click.option(
    "--name",
    type=str,
    default=None,
    help="One-sentence name for this agent session.",
)
def track_claude_command(name: str | None) -> None:
    """Start tracking a Claude Code session in LaminDB.

    Creates a Claude Code run, or resumes the existing run for a follow-up in
    the same conversation. Writes the active run UID and trace path to
    `.claude/` so that `lamin finish` can close the active tracking cycle.

    On `lamin finish`, records `n_tokens` (full billed total: input +
    output + cache tokens), `n_steps`, and `n_tool_calls` on `run.extra_data`.
    """
    from lamin_cli.agents.claude import track_claudecode_session

    return track_claudecode_session(name=name)


@track.command("copilot")
@click.option(
    "--name",
    type=str,
    default=None,
    help="One-sentence name for this agent session.",
)
def track_copilot_command(name: str | None) -> None:
    """Start tracking a GitHub Copilot session in LaminDB.

    Creates a Copilot run, or resumes the existing run for a follow-up in the
    same conversation. Writes the active run UID to `.copilot/` so that
    `lamin finish` can close the active tracking cycle.

    On `lamin finish`, records `n_steps` and `n_tool_calls` on
    `run.extra_data`. `n_tokens` is also recorded, but as an output-tokens-only
    lower bound: Copilot only persists full input/cache token accounting once
    the CLI process exits, which is after `lamin finish` already ran —
    so it is *not* directly comparable to Claude Code's `n_tokens`.
    """
    from lamin_cli.agents.copilot import track_copilot_session

    return track_copilot_session(name=name)


@track.command("cursor")
@click.option(
    "--name",
    type=str,
    default=None,
    help="One-sentence name for this agent session.",
)
def track_cursor_command(name: str | None) -> None:
    """Start or resume tracking a Cursor IDE Agent session in LaminDB."""
    from lamin_cli.agents.cursor import track_cursor_session

    return track_cursor_session(name=name)


@track.command("codex")
@click.option(
    "--name",
    type=str,
    default=None,
    help="One-sentence name for this agent session.",
)
def track_codex_command(name: str | None) -> None:
    """Start or resume tracking a Codex session in LaminDB.

    Creates a Codex run, or resumes the existing run for a follow-up in the
    same conversation. Writes the active run UID to `.codex/` so that
    `lamin finish` can close the active tracking cycle.

    On `lamin finish`, records `n_steps` and `n_tool_calls` on `run.extra_data`.
    """
    from lamin_cli.agents.codex import track_codex_session

    return track_codex_session(name=name)


@track.command("agentcore")
@click.option("--name", required=True, help="One-sentence name for this chat's task.")
def track_agentcore_command(name: str) -> None:
    """Start or resume tracking an AgentCore chat."""
    from lamin_cli.agents.agentcore import track_agentcore_session

    return track_agentcore_session(name=name)


def _finish_tracked_session() -> None:
    """Finish a tracked session.

    This can be a shell script or a supported agent session, including AgentCore.
    """
    from lamin_cli.agents import agentcore

    if agentcore.has_context():
        return agentcore.finish_agentcore_session()

    if os.environ.get("CURSOR_AGENT"):
        from lamin_cli.agents.cursor import finish_cursor_session
        return finish_cursor_session()

    from lamin_cli.agents.claude import _run_uid_file as _claude_run_uid_file
    if _claude_run_uid_file().exists():
        from lamin_cli.agents.claude import finish_claudecode_session
        return finish_claudecode_session()

    from lamin_cli.agents.copilot import _session_id_from_env
    if _session_id_from_env():
        from lamin_cli.agents.copilot import finish_copilot_session
        return finish_copilot_session()

    from lamin_cli.agents.codex import _thread_id_from_env
    if _thread_id_from_env():
        from lamin_cli.agents.codex import finish_codex_session
        return finish_codex_session()

    from lamin_cli._context import finish as finish_
    return finish_()


@track.command("finish", hidden=True)
def track_finish_command() -> None:
    """Deprecated alias for `lamin finish`."""
    logger.warning(
        "`lamin track finish` is deprecated and will be removed in a future release; "
        "use `lamin finish` instead."
    )
    return _finish_tracked_session()


@main.command()
def finish():
    """Finish a tracked session.

    This can be a shell script run, or a Claude Code, Copilot, Cursor, or Codex session.

    → Python/R alternative: {func}`~lamindb.finish` for (non-shell) scripts or notebooks
    """
    return _finish_tracked_session()


@main.command()
# entity can be a registry or an object in the registry
@click.argument("entity", type=str, default=None, required=False)
@click.option("--key", type=str, default=None, help="The key of an artifact, transform, or collection.")
@click.option("--uid", type=str, default=None, help="The uid of the entity.")
@click.option("--name", type=str, default=None, help="The name of the entity (record, project, ulabel, branch, feature, schema, space).")
@click.option("--project", type=str, default=None, help="A valid project name or uid.")
@click.option("--ulabel", type=str, default=None, help="A valid ulabel name or uid.")
@click.option("--record", type=str, default=None, help="A valid record name or uid.")
@click.option("--version", type=str, default=None, help="A version tag for the artifact, transform, or collection.")
@click.option("--features", multiple=True, help="Feature annotations (artifact/transform only). Supports: feature=value, feature=val1,val2, or feature=\"val1\",\"val2\"")
@click.option("--readme", "readme_path", type=click.Path(exists=True, path_type=Path), default=None, help="Path to a README file to attach as a readme block to the entity.")
@click.option("--comment", type=str, default=None, help="Comment text to attach as a comment block to the entity.")
def annotate(entity: str | None, key: str, uid: str, name: str, project: str, ulabel: str, record: str, version: str, features: tuple, readme_path: Path | None, comment: str | None):
    r"""Annotate an object.

    You can annotate with projects, labels, records, version tags, a readme, a comment, and, for artifacts, with features. For example,

    ```
    # via registry and --uid for any registry
    lamin annotate artifact --uid e2G7k9EVul4JbfsE --project "My Project"
    lamin annotate collection --uid abc123 --version "1.0"
    # via registry and --name for any registry that has a name field
    lamin annotate schema --name my_schema --readme README.md
    # via registry and --key for any registry that as a key field
    lamin annotate collection --key my_collection --version "1.0"
    # via URL for any registry
    lamin annotate https://lamin.ai/account/instance/artifact/e2G7k9EVul4JbfsE --project "My Project"
    lamin annotate https://lamin.ai/account/instance/schema/123456ABCDEF --readme README.md
    ```

    Annotating artifacts and transforms works via `--key` alone:

    ```
    lamin annotate --key raw/sample.fastq --project "My Project"
    lamin annotate --key raw/sample.fastq --ulabel "My ULabel" --record "Experiment 1"
    lamin annotate --key raw/sample.fastq --version "1.0"
    lamin annotate --key raw/sample.fastq --features perturbation=IFNG,DMSO cell_line=HEK297
    lamin annotate --key raw/sample.fastq --readme README.md  # adds a readme to the artifact
    lamin annotate --key raw/sample.fastq --comment "I think we should revisit this, tomorrow, WDYT?"
    lamin annotate --key my-notebook.ipynb --project "My Project"
    ```

    Branch defaults to the current branch:

    ```
    lamin annotate branch --readme README.md  # current branch; or --name my_branch
    ```

    → Python/R alternative: `artifact.features.add_values()` via {meth}`~lamindb.models.FeatureManager.add_values`, `artifact.projects.add()`, `artifact.ulabels.add()`, `artifact.records.add()`, ... via {meth}`~lamindb.models.RelatedManager.add`, and `artifact.version_tag = \"1.0\"; artifact.save()` for version tags.
    """
    from lamin_cli._annotate import (
        ANNOTATE_REGISTRIES,
        REGISTRIES_WITH_FEATURES,
        REGISTRIES_WITH_PROJECT_ULABEL_RECORD,
        REGISTRIES_WITH_VERSION,
        _add_block,
        _get_obj,
        _parse_features_list,
    )
    from lamin_cli._save import infer_registry_from_path

    # Handle URL: decompose and connect (same pattern as load/delete)
    if entity is not None and entity.startswith("https://"):
        url = entity
        instance, registry, uid = decompose_url(url)
        if registry not in ANNOTATE_REGISTRIES:
            raise click.ClickException(
                f"Annotate does not support {registry}. "
                f"Use: {', '.join(sorted(ANNOTATE_REGISTRIES))}"
            )
        ln_setup.connect(instance)
    else:
        if not ln_setup.settings.is_configured:
            raise click.ClickException(
                "Not connected to an instance. Please run: lamin connect account/name"
            )
        if entity is None:
            registry = infer_registry_from_path(key) if key is not None else "artifact"
        else:
            registry = entity
        if registry not in ANNOTATE_REGISTRIES:
            raise click.ClickException(
                f"Annotate does not support {registry}. "
                f"Use: {', '.join(sorted(ANNOTATE_REGISTRIES))}"
            )

    # import lamindb after connect went through
    import lamindb as ln

    try:
        obj = _get_obj(registry, key, uid, name)

        # Handle project annotation (artifact, transform, collection only)
        if project is not None and registry in REGISTRIES_WITH_PROJECT_ULABEL_RECORD:
            project_record = ln.Project.filter(
                ln.Q(name=project) | ln.Q(uid=project)
            ).one_or_none()
            if project_record is None:
                raise ln.errors.InvalidArgument(
                    f"Project '{project}' not found, either create it with `ln.Project(name='...').save()` or fix typos."
                )
            obj.projects.add(project_record)

        # Handle ulabel annotation (artifact, transform, collection only)
        if ulabel is not None and registry in REGISTRIES_WITH_PROJECT_ULABEL_RECORD:
            ulabel_record = ln.ULabel.filter(
                ln.Q(name=ulabel) | ln.Q(uid=ulabel)
            ).one_or_none()
            if ulabel_record is None:
                raise ln.errors.InvalidArgument(
                    f"ULabel '{ulabel}' not found, either create it with `ln.ULabel(name='...').save()` or fix typos."
                )
            obj.ulabels.add(ulabel_record)

        # Handle record annotation (artifact, transform, collection only)
        if record is not None and registry in REGISTRIES_WITH_PROJECT_ULABEL_RECORD:
            record_record = ln.Record.filter(
                ln.Q(name=record) | ln.Q(uid=record)
            ).one_or_none()
            if record_record is None:
                raise ln.errors.InvalidArgument(
                    f"Record '{record}' not found, either create it with `ln.Record(name='...').save()` or fix typos."
                )
            obj.records.add(record_record)

        # Handle version tag annotation (artifact, transform, collection only)
        if version is not None and registry in REGISTRIES_WITH_VERSION:
            obj.__class__.filter(uid=obj.uid).update(version_tag=version)
            obj.refresh_from_db()

        # Handle feature annotations (artifact, run, record only)
        if features and registry in REGISTRIES_WITH_FEATURES:
            feature_dict = _parse_features_list(features)
            obj.features.add_values(feature_dict)
    except ln.errors.InvalidArgument as e:
        raise click.ClickException(str(e)) from None

    if features and registry not in REGISTRIES_WITH_FEATURES:
        raise click.ClickException(
            "Feature annotations are only supported for artifact and transform."
        )

    # Handle readme annotation
    if readme_path is not None:
        readme_content = readme_path.read_text(encoding="utf-8")
        _add_block(obj, registry, readme_content, kind="readme")

    # Handle comment annotation
    if comment is not None:
        _add_block(obj, registry, comment, kind="comment")

    obj_rep = (
        obj.key
        if hasattr(obj, "key") and obj.key
        else obj.description
        if hasattr(obj, "description") and obj.description
        else obj.name
        if hasattr(obj, "name") and obj.name
        else obj.uid
    )
    logger.important(f"annotated {registry}: {obj_rep}")


_CommandBase = getattr(click, "RichCommand", click.Command)


class _RunCommand(_CommandBase):  # type: ignore[misc,valid-type]
    """Split the command line at `--`: lamin parses before it, the target gets after.

    Only arguments after `--` reach the target, so a lamin option can never be taken
    for a script option or vice versa, and new lamin options stay backward compatible.
    """

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        if "--" in args:
            separator = args.index("--")
            ctx.meta["target_args"] = args[separator + 1 :]
            args = args[:separator]
        else:
            ctx.meta["target_args"] = []
        try:
            return super().parse_args(ctx, args)
        except click.UsageError as error:
            if isinstance(error, click.NoSuchOption) or "extra argument" in str(error):
                raise click.UsageError(
                    f"{error.message}\nArguments for the target go after `--`, e.g.:"
                    " lamin run train.py -- --epochs 3",
                    ctx=error.ctx,
                ) from None
            raise


from lamin_cli._run import CREDENTIALS_VIA as RUN_CREDENTIALS_VIA
from lamin_cli._run import DEFAULT_PRESIGN_EXPIRY
from lamin_cli._run import EXECUTORS as RUN_EXECUTORS

_MODAL_ONLY = ("image_url", "packages", "cpu", "gpu")


# fmt: off
@main.command(cls=_RunCommand)
@click.argument("target", type=str)
@click.option("--where", type=click.Choice(list(RUN_EXECUTORS)), default=None, help="Where to run. Defaults to $LAMIN_RUN_WHERE, then `lamin settings run-where`, then local.")
@click.option("--project", type=str, default=None, help="A valid project name or uid to link the run to. On Modal, also names the app.")
@click.option("--register-output", "register_outputs", multiple=True, type=str, help="Register a file the target writes as an output artifact. Repeatable.")
@click.option("--access", type=str, default=None, help="Ordered, comma-separated access methods for `lamin://` URIs in the arguments; each URI gets the first that can serve it: `mount` (path in a mount or local storage), `cache` (path in the cache, downloading), `presigned` (https URL), `credentials` (storage URL plus credentials; reuses AWS credentials for the same Hub-managed root). Defaults to $LAMIN_RUN_ACCESS, then `lamin settings run-access`, then mount,cache.")
@click.option("--presign-expiry", type=click.IntRange(min=1), default=DEFAULT_PRESIGN_EXPIRY, show_default=True, help="Seconds a presigned URL stays valid. Only when --access allows presigned.")
@click.option("--credentials-via", type=click.Choice(list(RUN_CREDENTIALS_VIA)), default="env", show_default=True, help="How credentials reach the target when --access allows credentials: `env` (environment variables, fixed at launch), `file` (an AWS credentials file that lamin keeps fresh), `process` (an AWS config whose credential_process fetches fresh credentials; AWS SDKs only). Use file or process for long runs. s3 only for file and process.")
@click.option("--remount", is_flag=True, default=False, help="Remount a storage location if it serves stale metadata for an input.")
@click.option("--image-url", type=str, default=None, help="Modal only: a URL to the base docker image.")
@click.option("--packages", type=str, default=None, help="Modal only: a comma-separated list of additional packages.")
@click.option("--cpu", type=float, default=None, help="Modal only: CPU configuration.")
@click.option("--gpu", type=str, default=None, help="Modal only: the type of GPU (cuda images only).")
@click.option("--branch", type=str, default=None, help="A branch name or uid for the transform, run and any outputs. Defaults to the current local branch.")
@click.option("--space", type=str, default=None, help="A space name or uid for the transform, run and any outputs. Defaults to the current local space.")
@click.option("--upload-outputs", is_flag=True, default=False, help="Force outputs to upload even if the instance keeps artifacts local by default.")
@click.option("--dry-run", is_flag=True, default=False, help="Report what would be linked as inputs and registered as outputs, without executing the target or saving anything. Local only.")
@click.pass_context
# fmt: on
def run(
    ctx: click.Context,
    target: str,
    where: str | None,
    project: str | None,
    register_outputs: tuple[str, ...],
    access: str | None,
    presign_expiry: int,
    credentials_via: str,
    remount: bool,
    image_url: str | None,
    packages: str | None,
    cpu: float | None,
    gpu: str | None,
    branch: str | None,
    space: str | None,
    upload_outputs: bool,
    dry_run: bool,
):
    """Run a script or executable, tracked as a run.

    Arguments for the target go after `--`. Any `lamin://` URI among them, or the
    target itself, is replaced by a local path: read in place from a mounted storage
    location if there is one (see `lamin settings mount`), otherwise from the cache.

    ```
    lamin run train.py -- --data lamin://acme/data/artifact/key/train.parquet --epochs 3
    lamin run samtools -- view -b lamin://acme/data/artifact/3TrLu3AbQx9dZq2K -o out.bam
    lamin run --register-output out.bam align.sh -- --out out.bam
    lamin run --where modal --project my_project my_script.py
    lamin run --dry-run align.sh -- --out out.bam
    ```

    `--access` lists, in order, which methods may hand an input to the target. Each
    URI gets the first one that can serve it, and the log shows which one did and why
    earlier ones could not:

    - `mount`: a path inside a mount of its storage location, or in local storage
    - `cache`: a path in the cache, downloading the artifact if needed
    - `presigned`: a time-limited https URL (see `--presign-expiry`); files only
    - `credentials`: the unsigned storage URL, e.g. `s3://bucket/key` or
      `gs://bucket/key`, with credentials for the target: `AWS_*` variables (s3) or
      an access token in `CLOUDSDK_AUTH_ACCESS_TOKEN` and `GOOGLE_OAUTH_ACCESS_TOKEN`
      (gs)

    The default is `mount,cache`, so a target always gets local paths unless URLs are
    allowed. If no allowed method can serve a URI, nothing runs and the error lists
    why each failed. The list is as much about what to forbid as about order:
    `mount,presigned` never downloads, `mount,cache` never hands out URLs. Set a
    default with `$LAMIN_RUN_ACCESS` or `lamin settings run-access`.

    A process holds one AWS identity and one GCS token, so `credentials` serves
    inputs in argument order until one needs other credentials than an earlier one;
    that input falls through to the next allowed method. Mounts and presigned URLs
    carry per-location authorization, so allow one of them when inputs live in
    storage locations with different credentials. For Hub-managed S3 paths, lamin
    reuses one credential set when Hub resolves them to the same managed root;
    sharing a bucket or an artifact storage root alone is not sufficient.

    Environment variables are fixed when the target starts. For long runs on s3, pass
    `--credentials-via file`: lamin writes an AWS credentials file, refreshes it from
    LaminHub while the target runs, and points `AWS_SHARED_CREDENTIALS_FILE` at it,
    which helps tools that re-read it. AWS SDKs (boto3, aws cli) cache what they
    read, so use `--credentials-via process` for them instead: `AWS_CONFIG_FILE` then
    names a profile whose `credential_process` runs lamin to fetch fresh credentials
    whenever the SDK needs them. Tools with their own S3 client that read neither
    need `env`, or a mount (`lamin settings mount`). Refreshable delivery requires
    the S3 inputs to share one credential root.

    ```
    lamin run --access mount,presigned samtools -- view lamin://acme/data/artifact/key/a.bam
    lamin run --access credentials aws -- s3 cp lamin://acme/data/artifact/3TrLu3AbQx9dZq2K -
    lamin run --access mount,presigned,credentials,cache tool.sh -- lamin://... lamin://...
    ```

    URIs take two forms. The uid form matches nf-lamin; the key form accepts
    `space`, `branch` and `version` qualifiers:

    ```
    lamin://<owner>/<instance>/artifact/<uid>[/<subpath>]
    lamin://<owner>/<instance>/artifact/key/<key>[/<subpath>][?space=&branch=&version=]
    ```

    Resolved artifacts are linked as run inputs. The target receives
    `LAMIN_INITIATED_BY_RUN_UID`, so a script calling `ln.track()` records its run as
    a child of this one, plus `LAMIN_INPUT_PATHS` and `LAMIN_MOUNTS` (JSON) to
    translate URIs it reads from elsewhere, e.g. config files.

    The target's `--version` output, when it has one, is recorded in
    `run.params["tool_version"]`, not on its (possibly reused) transform. For a
    Python script, the interpreter's `pip freeze` is additionally snapshotted and
    linked as `run.environment`, mirroring what `ln.track()` does for its own
    process.

    Unlike inputs, which carry their own `?branch=&space=` in the URI, the
    transform/run/outputs otherwise inherit whatever branch/space the local machine
    is pointed at; pass `--branch`/`--space` to make this explicit instead.

    An output only registers if the target exits 0, and is uploaded or kept local
    following the instance's `keep_artifacts_local` setting; pass `--upload-outputs`
    to force it for this run. Use `--dry-run` to preview all of this first.

    → Python/R alternative: no equivalent
    """
    from lamin_cli._run import (
        DEFAULT_ACCESS,
        RunError,
        RunRequest,
        dispatch,
        resolve_access,
        resolve_where,
    )
    from lamin_cli._uri import InvalidLaminUri, UnresolvableLaminUri

    try:
        where_value, source = resolve_where(where)
        access_methods, _ = resolve_access(access)
    except RunError as error:
        raise click.ClickException(str(error)) from None

    modal_only = [
        f"--{name.replace('_', '-')}"
        for name in _MODAL_ONLY
        if ctx.params[name] is not None
    ]
    if modal_only and where_value != "modal":
        verb = "applies" if len(modal_only) == 1 else "apply"
        raise click.ClickException(
            f"{', '.join(modal_only)} only {verb} to --where modal, but this runs"
            f" {where_value} (from {source}). If meant for the target, pass it after"
            f" `--`: lamin run {target} -- {modal_only[0]} ..."
        )
    if access is not None and where_value != "local":
        raise click.ClickException("--access only supports --where local.")
    if "presigned" not in access_methods and presign_expiry != DEFAULT_PRESIGN_EXPIRY:
        raise click.ClickException("--presign-expiry only applies when --access allows presigned.")
    if "credentials" not in access_methods and credentials_via != "env":
        raise click.ClickException("--credentials-via only applies when --access allows credentials.")
    if dry_run and where_value == "modal":
        raise click.ClickException("--dry-run only supports --where local.")

    request = RunRequest(
        target=target,
        args=list(ctx.meta.get("target_args", [])),
        project=project,
        register_outputs=register_outputs,
        remount=remount,
        image_url=image_url,
        packages=packages,
        cpu=cpu,
        gpu=gpu,
        branch=branch,
        space=space,
        upload_outputs=upload_outputs,
        dry_run=dry_run,
        access=access_methods,
        presign_expiry=presign_expiry,
        credentials_via=credentials_via,
    )
    try:
        if dry_run:
            from lamin_cli._run import run_dry

            returncode = run_dry(request)
        else:
            returncode = dispatch(where_value, request)
    except (RunError, InvalidLaminUri, UnresolvableLaminUri) as error:
        raise click.ClickException(str(error)) from None
    if returncode != 0:
        raise SystemExit(returncode)


@main.group()
def integrations():
    """Use integrations.

    Examples:

    ```
    lamin integrations notion sync db7c1d2ec3a6495e859f8d21d533dd27
    lamin integrations notion sync db7c1d2ec3a6495e859f8d21d533dd27 --depth 1 --space my-space --apply
    ```

    → Python/R alternative: {func}`~lamindb.integrations.notion.sync_objects_from_notion`
    """


@integrations.group()
def notion():
    """Sync from Notion."""


@notion.command("sync")
@click.argument("notion_uuid", type=str)
@click.option(
    "--token",
    type=str,
    default=None,
    help="Notion API token. Defaults to the NOTION_TOKEN environment variable.",
)
@click.option(
    "--apply",
    is_flag=True,
    default=False,
    help="Apply writes to LaminDB. By default, runs as dry run.",
)
@click.option(
    "--depth",
    type=click.IntRange(0),
    default=0,
    show_default=True,
    help=(
        "How many levels of child pages and databases to walk. "
        "0 syncs only this page: a database id syncs its record type, "
        "and 1 also syncs its pages."
    ),
)
@click.option(
    "--space",
    type=str,
    default=None,
    help="A space name or uid. Defaults to the current space.",
)
def notion_sync(
    notion_uuid: str,
    token: str | None,
    apply: bool,
    depth: int,
    space: str | None,
) -> None:
    """Sync a Notion page or database into LaminDB records."""
    from lamindb.errors import InvalidArgument
    from lamindb.integrations.notion import sync_objects_from_notion

    try:
        sync_objects_from_notion(
            token=token,
            notion_uuid=notion_uuid,
            apply=apply,
            depth=depth,
            space=space,
        )
    except InvalidArgument as error:
        raise click.ClickException(str(error)) from None


main.add_command(settings)
main.add_command(migrate)
main.add_command(io)
main.add_command(integrations)


def _deprecated_cache_set(cache_dir: str) -> None:
    logger.warning("'lamin cache' is deprecated. Use 'lamin settings cache-dir' instead.")
    from lamindb_setup._cache import set_cache_dir

    set_cache_dir(cache_dir)


def _deprecated_cache_clear() -> None:
    logger.warning("'lamin cache' is deprecated. Use 'lamin settings cache-dir' instead.")
    from lamindb_setup._cache import clear_cache_dir

    clear_cache_dir()


def _deprecated_cache_get() -> None:
    logger.warning("'lamin cache' is deprecated. Use 'lamin settings cache-dir' instead.")
    from lamindb_setup._cache import get_cache_dir

    click.echo(f"The cache directory is {get_cache_dir()}")


@main.group("cache", hidden=True)
def deprecated_cache():
    """Deprecated. Use 'lamin settings cache-dir' instead."""


@deprecated_cache.command("set")
@click.argument(
    "cache_dir",
    type=click.Path(dir_okay=True, file_okay=False),
)
def _deprecated_cache_set_cmd(cache_dir: str) -> None:
    _deprecated_cache_set(cache_dir)


@deprecated_cache.command("clear")
def _deprecated_cache_clear_cmd() -> None:
    _deprecated_cache_clear()


@deprecated_cache.command("get")
def _deprecated_cache_get_cmd() -> None:
    _deprecated_cache_get()

main.add_command(hub)
main.add_command(evolve)

# https://stackoverflow.com/questions/57810659/automatically-generate-all-help-documentation-for-click-commands
# https://claude.ai/chat/73c28487-bec3-4073-8110-50d1a2dd6b84
def _generate_help() -> dict[str, dict[str, str | None]]:
    out: dict[str, dict[str, str | None]] = {}

    def recursive_help(
        cmd: Command, parent: Context | None = None, name: tuple[str, ...] = ()
    ) -> None:
        if getattr(cmd, "hidden", False):
            return
        ctx = click.Context(cmd, info_name=cmd.name, parent=parent)
        assert cmd.name
        name = (*name, cmd.name)
        command_name = " ".join(name)

        docstring = inspect.getdoc(cmd.callback)
        usage = cmd.get_help(ctx).split("\n")[0]
        options = cmd.get_help(ctx).split("Options:")[1]
        out[command_name] = {
            "help": usage + "\n\nOptions:" + options,
            "docstring": docstring,
        }

        for sub in getattr(cmd, "commands", {}).values():
            if getattr(sub, "hidden", False):
                continue
            recursive_help(sub, ctx, name=name)

    recursive_help(main)
    return out


if __name__ == "__main__":
    main()
