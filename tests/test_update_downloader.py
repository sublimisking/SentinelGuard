import base64
import hashlib
from io import BytesIO
from urllib.error import URLError

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey
)

import sentinelguard.updates.update_downloader as dl_module
from sentinelguard.updates.update_signing import build_message

from sentinelguard.updates.update_checker import (
    ReleaseAsset,
    ReleaseInfo
)
from sentinelguard.updates.update_downloader import (
    UpdateDownloader,
    UpdateDownloadError,
    select_installer
)


DATA = b"fake installer bytes" * 1000
GOOD_DIGEST = "sha256:" + hashlib.sha256(DATA).hexdigest()
URL = (
    "https://github.com/owner/repo/releases/download/"
    "v0.2.0/SentinelGuard-Setup.exe"
)


def make_asset(name="SentinelGuard-Setup.exe", size=len(DATA),
               digest=GOOD_DIGEST):
    return ReleaseAsset(
        name=name,
        download_url=URL,
        size=size,
        digest=digest
    )


PRIV = Ed25519PrivateKey.generate()
PUB = PRIV.public_key().public_bytes(
    serialization.Encoding.Raw, serialization.PublicFormat.Raw
)
TAG = "v0.2.0"
SIG_URL = URL + ".sig"


def sign(data=DATA, tag=TAG, name="SentinelGuard-Setup.exe"):
    digest = hashlib.sha256(data).hexdigest()
    return base64.b64encode(PRIV.sign(build_message(tag, name, digest)))


SIG_ASSET = ReleaseAsset("SentinelGuard-Setup.exe.sig", SIG_URL, None, None)


def dl(tmp_path, sig_asset=SIG_ASSET, **kwargs):
    downloader = UpdateDownloader(tmp_path, public_key=PUB, **kwargs)
    real = downloader.download

    def download(asset, progress=None):
        return real(asset, progress, sig_asset=sig_asset, tag=TAG)

    downloader.download = download
    return downloader


class Resp(BytesIO):
    final = None

    def geturl(self):
        return self.final


def serve(monkeypatch, data=DATA, sig=None, final_sig=None, final=None):
    sig = sign() if sig is None else sig

    def fake_urlopen(request, timeout, **kwargs):
        url = request.full_url
        is_sig = url.endswith(".sig")
        resp = Resp(sig if is_sig else data)
        resp.final = (final_sig if is_sig else final) or url
        return resp

    monkeypatch.setattr(dl_module, "urlopen", fake_urlopen)


def test_download_ok(monkeypatch, tmp_path):
    serve(monkeypatch)
    calls = []

    path = dl(tmp_path).download(
        make_asset(),
        progress=lambda got, total: calls.append(got)
    )

    assert path.read_bytes() == DATA
    assert calls[-1] == len(DATA)
    assert not list(tmp_path.glob("*.part"))


def test_bad_hash_removes_file(monkeypatch, tmp_path):
    serve(monkeypatch)
    asset = make_asset(digest="sha256:" + "0" * 64)

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(asset)

    assert list(tmp_path.iterdir()) == []


def test_size_mismatch(monkeypatch, tmp_path):
    serve(monkeypatch)

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset(size=5))


def test_missing_digest_refused(monkeypatch, tmp_path):
    serve(monkeypatch)

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset(digest=None))


def test_missing_digest_allowed_when_disabled(monkeypatch, tmp_path):
    serve(monkeypatch)

    path = dl(tmp_path, require_digest=False).download(
        make_asset(digest=None)
    )

    assert path.exists()


def test_unsafe_name_refused(monkeypatch, tmp_path):
    serve(monkeypatch)

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(
            make_asset(name="..\\evil.exe")
        )


def test_network_error(monkeypatch, tmp_path):

    def fail(request, timeout, **kwargs):
        raise URLError("offline")

    monkeypatch.setattr(dl_module, "urlopen", fail)

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset())

    assert list(tmp_path.iterdir()) == []


def test_select_installer():
    release = ReleaseInfo(
        tag="v0.2.0", title="", is_prerelease=False,
        notes="", page_url="",
        assets=(
            make_asset(name="source.zip"),
            make_asset(name="SentinelGuard-UsbShield-v0.2.0-Setup.exe"),
            make_asset(name="SentinelGuard-Setup.exe")
        )
    )

    assert select_installer(release).name == "SentinelGuard-Setup.exe"


def test_signature_file_saved(monkeypatch, tmp_path):
    serve(monkeypatch)
    path = dl(tmp_path).download(make_asset())

    assert (tmp_path / (path.name + ".sig")).read_bytes() == sign()


def test_missing_sig_asset_refused(monkeypatch, tmp_path):
    serve(monkeypatch)

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path, sig_asset=None).download(make_asset())

    assert list(tmp_path.iterdir()) == []


def test_wrong_signature_refused(monkeypatch, tmp_path):
    other = Ed25519PrivateKey.generate()
    digest = hashlib.sha256(DATA).hexdigest()
    bad = base64.b64encode(other.sign(
        build_message(TAG, "SentinelGuard-Setup.exe", digest)
    ))
    serve(monkeypatch, sig=bad)

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset())

    assert list(tmp_path.iterdir()) == []


def test_signature_for_other_version_refused(monkeypatch, tmp_path):
    serve(monkeypatch, sig=sign(tag="v0.1.0"))

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset())

    assert list(tmp_path.iterdir()) == []


def test_signature_for_other_filename_refused(monkeypatch, tmp_path):
    serve(monkeypatch, sig=sign(name="Other-Setup.exe"))

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset())

    assert list(tmp_path.iterdir()) == []


def test_garbage_or_oversize_signature_refused(monkeypatch, tmp_path):
    for sig in (b"not base64!!", b"A" * 5000):
        serve(monkeypatch, sig=sig)

        with pytest.raises(UpdateDownloadError):
            dl(tmp_path).download(make_asset())

        assert list(tmp_path.iterdir()) == []


EVIL = "https://evil.example.com/x.sig"


def test_sig_redirect_to_untrusted_host_refused(monkeypatch, tmp_path):
    serve(monkeypatch, final_sig=EVIL)

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset())

    assert list(tmp_path.iterdir()) == []


def test_exe_redirect_to_untrusted_host_refused(monkeypatch, tmp_path):
    serve(monkeypatch, final="http://github.com/x")

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset())

    assert list(tmp_path.iterdir()) == []


def test_redirect_to_githubusercontent_allowed(monkeypatch, tmp_path):
    serve(
        monkeypatch,
        final="https://release-assets.githubusercontent.com/a",
        final_sig="https://release-assets.githubusercontent.com/b"
    )

    assert dl(tmp_path).download(make_asset()).exists()


def test_untrusted_first_sig_url_refused(monkeypatch, tmp_path):
    serve(monkeypatch)
    bad = ReleaseAsset("SentinelGuard-Setup.exe.sig", EVIL, None, None)

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path, sig_asset=bad).download(make_asset())

    assert list(tmp_path.iterdir()) == []


def test_other_repo_path_refused(monkeypatch, tmp_path):
    serve(monkeypatch)
    downloader = dl(tmp_path)
    downloader.owner, downloader.repo = "me", "mine"

    with pytest.raises(UpdateDownloadError):
        downloader.download(make_asset())


def test_failure_after_download_removes_part(monkeypatch, tmp_path):
    serve(monkeypatch, sig=b"garbage")

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset())

    assert not list(tmp_path.glob("*.part"))
    assert not list(tmp_path.glob("*.sig"))


def test_symlink_sig_target_refused(monkeypatch, tmp_path):
    serve(monkeypatch)
    victim = tmp_path / "victim.txt"
    victim.write_text("keep")
    link = tmp_path / "SentinelGuard-Setup.exe.sig"

    try:
        link.symlink_to(victim)
    except OSError:
        pytest.skip("sembolik baglanti olusturulamadi")

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset())

    assert victim.read_text() == "keep"
    assert not list(tmp_path.glob("*.part"))


def test_other_githubusercontent_host_refused(monkeypatch, tmp_path):
    serve(monkeypatch, final="https://objects.githubusercontent.com/a")

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset())


def test_redirect_handler_checks_before_following():
    from urllib.request import Request

    seen = []

    def check(url):
        seen.append(url)
        if "evil" in url:
            raise UpdateDownloadError("x")

    handler = dl_module._CheckedRedirect(check)
    req = Request("https://github.com/o/r/releases/download/v/x")

    with pytest.raises(UpdateDownloadError):
        handler.redirect_request(
            req, None, 302, "Found", {}, "https://evil.example.com/x"
        )

    ok = handler.redirect_request(
        req, None, 302, "Found", {},
        "https://release-assets.githubusercontent.com/x"
    )

    assert ok is not None and len(seen) == 2


def test_cleanup_leaves_other_downloads_files(monkeypatch, tmp_path):
    serve(monkeypatch, sig=b"garbage")
    other_part = tmp_path / "SentinelGuard-Setup.exe.part"
    other_sig = tmp_path / "SentinelGuard-Setup.exe.abcd.sigpart"
    other_part.write_bytes(b"other")
    other_sig.write_bytes(b"other")

    with pytest.raises(UpdateDownloadError):
        dl(tmp_path).download(make_asset())

    assert other_part.read_bytes() == b"other"
    assert other_sig.read_bytes() == b"other"
    assert len(list(tmp_path.iterdir())) == 2


def test_temp_names_are_unique(monkeypatch, tmp_path):
    serve(monkeypatch)
    names = []
    real = UpdateDownloader._create_new

    def spy(path):
        names.append(path.name)
        return real(path)

    monkeypatch.setattr(UpdateDownloader, "_create_new", staticmethod(spy))
    dl(tmp_path).download(make_asset())
    dl(tmp_path).download(make_asset())

    assert len(names) == len(set(names)) == 4
