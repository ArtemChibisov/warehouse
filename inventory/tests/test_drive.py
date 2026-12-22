import pytest

from inventory.drive import extract_file_id, image_url, photo_src

FILE_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"


@pytest.mark.parametrize(
    "url",
    [
        f"https://drive.google.com/file/d/{FILE_ID}/view?usp=sharing",
        f"https://drive.google.com/file/d/{FILE_ID}/view",
        f"https://drive.google.com/file/d/{FILE_ID}",
        f"https://drive.google.com/open?id={FILE_ID}",
        f"https://drive.google.com/uc?id={FILE_ID}&export=view",
        f"https://docs.google.com/uc?export=download&id={FILE_ID}",
        f"  https://drive.google.com/file/d/{FILE_ID}/view  ",
    ],
)
def test_extract_file_id(url):
    assert extract_file_id(url) == FILE_ID


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not a url",
        f"https://example.com/file/d/{FILE_ID}/view",  # not Drive
        f"ftp://drive.google.com/file/d/{FILE_ID}",
        "https://drive.google.com/drive/folders/",  # no file id
        "https://drive.google.com/open?id=short",
        f"https://drive.google.com.evil.com/file/d/{FILE_ID}/view",
    ],
)
def test_extract_file_id_rejects(url):
    assert extract_file_id(url) is None


def test_image_url():
    assert image_url(FILE_ID) == f"https://drive.google.com/thumbnail?id={FILE_ID}&sz=w1000"
    assert image_url(FILE_ID, 300).endswith("&sz=w300")


def test_photo_src():
    assert photo_src(f"https://drive.google.com/file/d/{FILE_ID}/view") == image_url(FILE_ID)
    assert photo_src("") is None
    assert photo_src("https://example.com/a.jpg") is None
