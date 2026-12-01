from laminprofiler import laminprofiler


@laminprofiler("yncLUHaz1NcpMOSP", fail_seconds=0.28)
def profile_import_lamin_cli():
    import lamin_cli
