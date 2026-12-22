"""The demo Immich in --photos mode: files in, Immich-shaped answers out."""
import io
import json
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
import pytest
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import demo_immich as demo  # noqa: E402
def test_photos_mode(tmp_path, monkeypatch):
    Image.new("RGB", (3000, 2000), "red").save(tmp_path / "a.jpg")
    Image.new("RGB", (2000, 3000), "blue").save(tmp_path / "b.jpg")
    for name in ("ASSETS", "ON_ASSET", "PHOTOS"):  # restore the generated set afterwards
        monkeypatch.setattr(demo, name, type(getattr(demo, name))(getattr(demo, name)))
    demo.load_photos(tmp_path)
    server = ThreadingHTTPServer(("127.0.0.1", 0), demo.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        def get(path, body=None):
            req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), method="GET" if body is None else "POST")
            return urllib.request.urlopen(req).read()
        assert json.loads(get("/api/albums"))[0]["albumName"] == "Frame"
        assets = json.loads(get("/api/search/random", {"size": 10}))
        assert sorted((a["width"], a["height"]) for a in assets) == [(2000, 3000), (3000, 2000)]
        assert len({a["id"] for a in assets}) == 2
        prev = Image.open(io.BytesIO(get(f"/api/assets/{assets[0]['id']}/thumbnail?size=preview")))
        thumb = Image.open(io.BytesIO(get(f"/api/assets/{assets[0]['id']}/thumbnail?size=thumbnail")))
        assert max(prev.size) == demo.PREVIEW_PX and max(thumb.size) == demo.THUMB_PX
    finally:
        server.shutdown()
        server.server_close()
