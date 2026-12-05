import asyncio
import pytest
from PIL import Image
from app.media.secure_web import identify,clean_image,digest,download_extended
from app.media.ffmpeg import decoder_env,local_inputs
from app.media.resolver import download_public_media,UnsafeMediaURL

def test_disallow_html_playlist_and_zip(tmp_path):
    source=tmp_path/"raw"
    for payload in [b"<html>not a movie",b"#EXTM3U\nhttp://example.com",b"PK\x03\x04zip"]:
        source.write_bytes(payload)
        with pytest.raises(ValueError): identify(source,"video","video/mp4")
        with pytest.raises(ValueError): identify(source,"image","image/jpeg")

def test_image_reencode_and_hash(tmp_path):
    source=tmp_path/"raw.png";out=tmp_path/"clean.jpg"
    Image.new("RGB",(100,50),"red").save(source)
    identify(source,"image","image/png")
    clean_image(source,out,48)
    with Image.open(out) as img: assert img.format=="JPEG" and img.width==48
    assert len(digest(source))==64

def test_decoder_has_no_api_secrets(monkeypatch):
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY","secret")
    assert "SUPABASE_SERVICE_ROLE_KEY" not in decoder_env()
    assert local_inputs(["-i","file.mp4"])==["-protocol_whitelist","file,pipe","-threads","1","-i","file.mp4"]
    assert local_inputs(["-i","a.mp4","-i","b.mp4"])==["-protocol_whitelist","file,pipe","-threads","1","-i","a.mp4","-protocol_whitelist","file,pipe","-threads","1","-i","b.mp4"]

def test_quarantine_and_host_gate(tmp_path,monkeypatch):
    monkeypatch.setenv("SECURE_WEB_MEDIA_ENABLED","false")
    with pytest.raises(ValueError):
        asyncio.run(download_extended({"kind":"image","provenance":{"source":"archive"}},tmp_path/"raw"))
    with pytest.raises(UnsafeMediaURL):
        asyncio.run(download_public_media("https://archive.org.evil.example/x",tmp_path/"raw",allowed_hosts=("archive.org",)))

def test_web_license_is_asset_specific_and_same_origin():
    import json
    from app.media.licensed_web import extract_candidates
    data={"@type":"ImageObject","name":"Actual photograph","creator":{"name":"Author"},"contentUrl":"https://example.org/media/photo.jpg","license":"https://creativecommons.org/licenses/by/4.0/"}
    page=lambda x:'<script type="application/ld+json">'+json.dumps(x)+'</script>'
    out=extract_candidates(page(data),"https://example.org/story","image")
    assert len(out)==1 and out[0]["license"]=="CC BY 4.0"
    assert not extract_candidates(page({**data,"license":"https://creativecommons.org/licenses/by-nc/4.0/"}),"https://example.org/story","image")
    assert not extract_candidates(page({**data,"contentUrl":"https://other.example/media.jpg"}),"https://example.org/story","image")
    assert not extract_candidates(page({"@type":"Article","license":data["license"],"image":{k:v for k,v in data.items() if k!="license"}}),"https://example.org/story","image")
    assert not extract_candidates(page({"@type":"ImageObject","name":"image","contentUrl":"https://example.org/a.jpg"}),"https://example.org/story","image")

def test_unused_rejected_media_are_not_downloaded():
    from app.media.supabase_resolver import _media_ids
    film={"media":[{"id":"rejected"},{"id":"used"},{"id":"music"}],"scenes":[{"shots":[{"mediaRef":"used"}]}],"audio":{"tracks":[{"mediaRef":"music"}]}}
    assert set(_media_ids(film))=={"used","music"}

def test_unverified_web_references_require_opt_in_and_keep_provenance():
    from app.media.licensed_web import extract_candidates
    html='<meta property="og:title" content="Ray scattering"><meta property="og:image" content="/media/rays.jpg">'
    assert extract_candidates(html,"https://science.example/page","image")==[]
    rows=extract_candidates(html,"https://science.example/page","image",True)
    assert len(rows)==1
    row=rows[0]
    assert row["rights_status"]=="unverified" and row["license_url"] is None
    assert row["url"]=="https://science.example/page" and row["download_url"]=="https://science.example/media/rays.jpg"
    assert not extract_candidates(html.replace("/media/rays.jpg","https://unrelated.example/rays.jpg"),"https://science.example/page","image",True)
    assert not extract_candidates(html.replace("rays.jpg","rays.svg"),"https://science.example/page","image",True)
    assert not extract_candidates('<meta property="og:video" content="/movie.m3u8">',"https://science.example/page","video",True)

def test_unverified_bytes_and_render_resolution(tmp_path,monkeypatch):
    from app.media import licensed_web
    from app.media import secure_web
    from app.media.supabase_resolver import resolve_film_media
    page="https://science.example/rays.png"
    path=tmp_path/"source.png"
    Image.new("RGB",(640,360),"blue").save(path)
    initial=path.read_bytes()
    media=asyncio.run(licensed_web.licensed_page_candidates(page,"image",True))[0]
    row={"id":"asset","kind":"image","source":"search","user_id":"owner","provenance":media}
    def synth(data):
        async def get(url,target,limit,*,allowed_hosts):
            assert url==page
            assert allowed_hosts==("science.example",)
            assert limit<14*1024*1024
            target.write_bytes(data)
            return len(data),"image/png"
        return get
    monkeypatch.setattr(secure_web,"download_public_media",synth(initial))
    class DB:
        async def read_media_assets(self,project,needed):
            return [row]
    scene={"shots":[{"mediaRef":"asset","visualEvidence":{"assetSha256":digest(path),"contentSafetyChecked":True}}]}
    film={"media":[{"id":"asset"}],"scenes":[scene]}
    files,warnings,credits=asyncio.run(resolve_film_media(film,"p","owner",DB(),tmp_path))
    assert files["asset"].suffix==".jpg"
    assert credits[0]["rights_status"]=="unverified" and credits[0]["url"]==page
    import subprocess
    result=tmp_path/"render.mp4"
    subprocess.run(["ffmpeg","-v","error","-loop","1","-i",str(files["asset"]),"-t","1","-c:v","libx264","-pix_fmt","yuv420p",str(result)],check=True)
    assert result.read_bytes()[4:8]==b"ftyp"
    monkeypatch.setattr(secure_web,"download_public_media",synth(initial+b"changed"))
    files,_,_=asyncio.run(resolve_film_media(film,"p","owner",DB(),tmp_path))
    assert not files
