import asyncio
import base64
import io
from pathlib import Path
from PIL import Image, ImageChops
from app.core.motion_policy import motion_spec_issues
from app.media import shortlist_thumbnails as thumbs
from app.media.motion_graphics import render_motion_graphic, render_motion_frames

def test_bounded_contact_sheet_retains_only_labels_with_real_images(monkeypatch):
    async def thumbnail(item):
        return None if item["label"] == "B" else Image.new("RGB",(50,50),"#FF6023")
    monkeypatch.setattr(thumbs,"_thumbnail",thumbnail)
    result = asyncio.run(thumbs.make_shortlist_sheet([{"label":"A"},{"label":"B"},{"label":"C"}]))
    assert result["labels"] == ["A","C"]
    im = Image.open(io.BytesIO(base64.b64decode(result["jpegBase64"])))
    assert im.size == (568,192)

def test_sky_diagram_is_animated_and_rejects_unrelated_quotes(tmp_path:Path):
    q = "Au coucher du Soleil, la lumière traverse une plus grande épaisseur d’atmosphère."
    s = {"type":"sky_light_paths","items":[{"text":"Au coucher du Soleil"}]}
    assert not motion_spec_issues(q,q,s)
    assert motion_spec_issues("Recette de gâteau.", "Recette de gâteau.", s)
    n=render_motion_frames(tmp_path, spec=s, scene_title="Lumière",scene_number=1,
                           width=640,height=360,duration=2,caption_safe=True)
    assert n==16
    with Image.open(tmp_path/"frame_0000.png") as a, Image.open(tmp_path/"frame_0015.png") as b:
        assert ImageChops.difference(a,b).getbbox() is not None
    out=tmp_path/"diagram.mp4"
    asyncio.run(render_motion_graphic(out,spec=s,scene_title="Lumière",scene_number=1,width=640,height=360,
                                    fps=25,duration=2,workdir=tmp_path,caption_safe=True))
    assert out.stat().st_size > 5000

def test_generated_drawing_uses_primitives_without_allowing_markup(tmp_path):
    shapes=[
        dict(shape="circle",color="gold",x1=8,y1=10,x2=28,y2=34),
        dict(shape="ellipse",color="blue",x1=45,y1=52,x2=87,y2=88),
        dict(shape="arrow",color="light",x1=28,y1=32,x2=54,y2=62),
        dict(shape="ring",color="teal",x1=39,y1=45,x2=95,y2=95),
    ]
    q="La lumière atteint ensuite notre planète."
    spec={"type":"drawn_illustration","items":[{"text":q}],"shapes":shapes}
    assert not motion_spec_issues(q,q,spec)
    assert motion_spec_issues(q,q,{**spec,"shapes":[{**shapes[0],"text":"write"}]+shapes[1:]})
    assert render_motion_frames(tmp_path,spec=spec,scene_title="",scene_number=1,width=640,height=360,duration=2)==16
    with Image.open(tmp_path/"frame_0000.png") as a, Image.open(tmp_path/"frame_0015.png") as b:
        assert ImageChops.difference(a,b).getbbox() is not None
