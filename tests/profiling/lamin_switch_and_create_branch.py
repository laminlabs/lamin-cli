import lamindb as ln
import pytest
from lamin_cli.hub import switch_branch
from laminprofiler import laminprofiler

BRANCH_NAME = "test-branch-profiling"


@pytest.fixture
def benchmarks_instance():
    """Connected instance. Outside the timed rounds."""
    ln.connect("laminlabs/lamindb-benchmarks")
    yield


def _delete_branch() -> None:
    try:
        ln.Branch.get(name=BRANCH_NAME).delete(permanent=True)
    except ln.errors.ObjectDoesNotExist:
        return


@laminprofiler("hxiYuZ7EH3L7SzyJ", fail_seconds=1.2)
def profile_lamin_switch_and_create_branch(benchmark, benchmarks_instance):
    """Time switching onto a newly created branch."""

    def switch():
        switch_branch(BRANCH_NAME, create=True)

    benchmark.pedantic(
        switch,
        setup=_delete_branch,
        teardown=_delete_branch,
        rounds=1,
        iterations=1,
        warmup_rounds=1,
    )
