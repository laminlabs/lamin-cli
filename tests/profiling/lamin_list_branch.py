import lamindb as ln
import pytest
from lamin_cli.hub import list_branches
from laminprofiler import laminprofiler


@pytest.fixture
def benchmarks_instance():
    """Connected instance. Outside the timed rounds."""
    ln.connect("laminlabs/lamindb-benchmarks")
    yield


@laminprofiler("HOvCoUZeb8o1x3TQ", fail_seconds=1.2)
def profile_lamin_list_branch(benchmark, benchmarks_instance):
    """Time listing branches on the connected instance."""

    def list_them():
        list_branches()

    benchmark.pedantic(list_them, rounds=1, iterations=1, warmup_rounds=1)
