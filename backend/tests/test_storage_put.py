"""GridFS.find: второй позиционный аргумент — это skip, не projection (иначе 500 на загрузке картинок)."""


def test_put_object_does_not_pass_projection_positionally(monkeypatch):
    import storage

    class FakeFiles:
        def find(self, filter=None, *args, **kwargs):
            assert args == (), "GridFS.find: second positional arg is skip, not projection"
            return []

        def put(self, data, **kwargs):
            return "file-id"

        def delete(self, file_id):
            pass

    class FakeFS:
        files = FakeFiles()

    monkeypatch.setattr(storage, "_files", lambda: FakeFS())
    res = storage.put_object("signal-trader/own/u/x.png", b"png", "image/png")
    assert res == {"path": "signal-trader/own/u/x.png", "id": "file-id"}
