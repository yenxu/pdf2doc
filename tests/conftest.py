import pytest
from sample_pdf import make_sample, make_scanned


@pytest.fixture(scope="session")
def pdfs(tmp_path_factory):
    folder = tmp_path_factory.mktemp("pdfs")
    make_sample(folder / "sample.pdf")
    make_scanned(folder / "scanned.pdf")
    return folder


@pytest.fixture(scope="session")
def sample(pdfs):
    return pdfs / "sample.pdf"
