from concurrent.futures import ThreadPoolExecutor

from django.db import OperationalError, ProgrammingError
from lamindb_setup import logger


def _count_instance_records(
    space_ids: list[int] | None = None,
) -> dict[str, int]:
    """Count SQLRecord rows that an export would include.

    Registries with a `space_id` column are limited to `space_ids`. The default
    is the `all` space (id=1), matching `lamindb_setup.io.export_db`.

    Returns:
        Dictionary mapping table names (format: "app_label.ModelName") to their record counts.

    Example:
        >>> counts = _count_instance_records()
        >>> counts
        {'lamindb.Artifact': 1523, 'lamindb.Collection': 42, 'bionty.Gene': 60000}
    """
    # Import here to ensure that models are loaded
    from django.apps import apps
    from lamindb.models import SQLRecord
    from lamindb_setup.io import DEFAULT_EXPORT_SPACE_ID

    if space_ids is None:
        included_space_ids = [DEFAULT_EXPORT_SPACE_ID]
    else:
        included_space_ids = [int(space_id) for space_id in space_ids]

    def _count_model(model):
        """Count records for a single model."""
        table_name = f"{model._meta.app_label}.{model.__name__}"
        try:
            queryset = model.objects.all()
            has_space = any(
                field.column == "space_id" for field in model._meta.concrete_fields
            )
            if has_space:
                queryset = queryset.filter(space_id__in=included_space_ids)
            return (table_name, queryset.count())
        except (OperationalError, ProgrammingError) as e:
            logger.warning(f"Could not count {table_name}: {e}")
            return (table_name, 0)

    models = [m for m in apps.get_models() if issubclass(m, SQLRecord)]

    with ThreadPoolExecutor(max_workers=10) as executor:
        results = executor.map(_count_model, models)

    return dict(results)


def _compare_record_counts(
    original: dict[str, int], clone: dict[str, int]
) -> dict[str, tuple[int, int]]:
    """Compare record counts and return mismatches."""
    mismatches = {}

    all_tables = set(original.keys()) | set(clone.keys())

    for table in all_tables:
        orig_count = original.get(table, 0)
        clone_count = clone.get(table, 0)

        # we allow a difference of 1 because of tracking
        # new records during the cloning process
        if abs(clone_count - orig_count) > 1:
            mismatches[table] = (orig_count, clone_count)

    return mismatches
