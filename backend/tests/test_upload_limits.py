import asyncio

from app.utils.file_utils import read_upload_limited


class ChunkedUpload:
    def __init__(self, chunks):
        self._chunks = iter(chunks)

    async def read(self, _size):
        return next(self._chunks, b"")


def test_bounded_upload_read_accepts_exact_limit():
    upload = ChunkedUpload([b"abc", b"def"])
    assert asyncio.run(read_upload_limited(upload, 6, chunk_size=3)) == b"abcdef"


def test_bounded_upload_read_rejects_unknown_oversize():
    upload = ChunkedUpload([b"abc", b"def", b"g"])
    try:
        asyncio.run(read_upload_limited(upload, 6, chunk_size=3))
        rejected = False
    except ValueError:
        rejected = True
    assert rejected is True
