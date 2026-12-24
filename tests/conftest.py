import io

import pytest
from PIL import Image

import main


@pytest.fixture(autouse=True)
def photo_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def client():
    return main.app.test_client()


@pytest.fixture
def jpeg():
    """Makes a JPEG with a GPS position and an orientation tag."""
    def make(width=3000, height=1500):
        image = Image.new("RGB", (width, height), "orange")
        exif = Image.Exif()
        exif[0x0112] = 6  # turned a quarter
        exif.get_ifd(0x8825)[1] = "N"
        exif.get_ifd(0x8825)[2] = (59.0, 19.0, 45.0)
        out = io.BytesIO()
        image.save(out, "JPEG", exif=exif)
        return out.getvalue()
    return make
