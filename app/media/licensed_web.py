"""Public Web media discovery, with explicit distinction between known and unverified rights."""
from __future__ import annotations
import asyncio, hashlib, json, re, tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from app.media.resolver import validate_remote_url, download_public_media

UNKNOWN_LICENSE="Licence non renseignée"
_BAD=re.compile(r"\b(?:pornography|pornhub|xxx|nsfw|hentai|gore|snuff|nudity|nude|sexually explicit)\b",re.I)
def public_https(value:str)->str:
    url=validate_remote_url(value)
    p=urlsplit(url)
    if p.scheme!="https" or p.port not in (None,443) or _BAD.search(url) or len(url)>2048:
        raise ValueError("URL publique HTTPS requise.")
    return url

def license_record(value):
    if not isinstance(value,str): return None
    try:
        p=urlsplit(value)
        if p.hostname not in {"creativecommons.org","www.creativecommons.org"} or p.scheme not in {"http","https"} or p.username or p.password or p.port: return None
        m=re.fullmatch(r"/licenses/by/(4\.0|3\.0|2\.5|2\.0|1\.0)/?",p.path)
        if m: return "CC BY "+m[1],"https://creativecommons.org/licenses/by/"+m[1]+"/"
        m=re.fullmatch(r"/publicdomain/(zero|mark)/1\.0/?",p.path)
        if m: return ("CC0 1.0" if m[1]=="zero" else "Public Domain Mark 1.0"),"https://creativecommons.org/publicdomain/"+m[1]+"/1.0/"
    except (TypeError,ValueError): pass
    return None

class _LD(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.capture=False;self.parts=[];self.blocks=[];self.meta={}
    def handle_starttag(self,tag,attrs):
        a={str(k).lower():v for k,v in attrs if v is not None}
        if tag=="meta" and len(self.meta)<48:
            key=a.get("property",a.get("name","")).casefold()
            if key in {"og:title","og:image","og:image:secure_url","og:video","og:video:secure_url","twitter:image","author","robots"} and len(a.get("content",""))<=2048:
                self.meta.setdefault(key,a.get("content",""))
        if tag=="script" and a.get("type","").lower()=="application/ld+json":
            self.capture=True;self.parts=[]
    def handle_data(self,data):
        if self.capture: self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=="script" and self.capture:
            self.capture=False
            if len(self.blocks)<16: self.blocks.append("".join(self.parts))

def _nodes(value,depth=0):
    if depth>12:return
    if isinstance(value,list):
        for x in value[:100]: yield from _nodes(x,depth+1)
    elif isinstance(value,dict):
        yield value
        for key in ("@graph","image","video","associatedMedia","subjectOf","mainEntity","hasPart"):
            if key in value:yield from _nodes(value[key],depth+1)

def _name(value):
    if isinstance(value,list):return ", ".join(filter(None,(_name(v) for v in value[:5])))[:200]
    if isinstance(value,dict):value=value.get("name")
    return value.strip()[:200] if isinstance(value,str) else ""

def _candidate(page, content, kind, title, author, rights=None):
    try: url=public_https(urljoin(page,content))
    except (ValueError,TypeError):return None
    host=urlsplit(page).hostname
    dest=urlsplit(url).hostname
    if not host or not dest or (dest!=host and not dest.endswith("."+host)):return None
    if not title or _BAD.search(author+" "+title):return None
    ident=hashlib.sha256((page+"\n"+url).encode()).hexdigest()[:32]
    license,lic_url=rights or (UNKNOWN_LICENSE,None)
    return dict(id="web:"+ident,source="web",kind=kind,title=title,author=author or "Auteur non renseigné",
                license=license,license_url=lic_url,rights_status="declared" if rights else "unverified",
                url=page,download_url=url,attribution=(author+" — " if author else "")+license+" — "+page,
                restrictions=(["Attribution obligatoire"] if license.startswith("CC BY") else []))

def _looks_direct(url,kind):
    return urlsplit(url).path.lower().endswith((".jpg",".jpeg",".png",".webp") if kind=="image" else (".mp4",))

def extract_candidates(html:str,page_url:str,kind:str,include_unverified:bool=False):
    """Only a MediaObject's own metadata can declare its license. Optional
    unlabeled candidates remain labeled unverified, never inferred as licensed."""
    page=public_https(page_url)
    parser=_LD();parser.feed(html[:2_000_000])
    items={}
    def add(content,title,author,rights=None):
        if not isinstance(content,str):return
        c=_candidate(page,content,kind,title,author,rights)
        if not c:return
        prev=items.get(c["download_url"])
        if not prev or (rights and prev["rights_status"]=="unverified"):
            items[c["download_url"]]=c
    for block in parser.blocks:
        try: raw=json.loads(block)
        except (ValueError,RecursionError): continue
        for node in _nodes(raw):
            types=node.get("@type",[])
            if isinstance(types,str):types=[types]
            if not isinstance(types,list):continue
            types={str(x).rstrip("/").rsplit("/",1)[-1] for x in types}
            if ("ImageObject" if kind=="image" else "VideoObject") not in types:continue
            rights=license_record(node.get("license"));author=_name(node.get("creator") or node.get("author"))
            title=_name(node.get("name") or node.get("caption") or node.get("description"))
            content=node.get("contentUrl")
            if rights and author and title:add(content,title,author,rights)
            elif include_unverified and len(items)<24 and isinstance(content,str) and _looks_direct(urljoin(page,content),kind):
                add(content,title or _name(parser.meta.get("og:title")) or ("Visuel de "+str(urlsplit(page).hostname)),author)
    if include_unverified:
        title=_name(parser.meta.get("og:title")) or ("Visuel de "+str(urlsplit(page).hostname))
        author=_name(parser.meta.get("author"))
        keys=("og:image:secure_url","og:image","twitter:image") if kind=="image" else ("og:video:secure_url","og:video")
        for key in keys:
            content=parser.meta.get(key)
            if content and _looks_direct(urljoin(page,content),kind):add(content,title,author)
    return sorted(items.values(),key=lambda r:r["rights_status"]!="declared")[:3]

async def licensed_page_candidates(url:str,kind:str,include_unverified:bool=False):
    if kind not in {"image","video"}:return []
    page=public_https(url);host=urlsplit(page).hostname
    if include_unverified and _looks_direct(page,kind):
        c=_candidate(page,page,kind,"Visuel de "+str(host),"")
        return [c] if c else []
    with tempfile.TemporaryDirectory(prefix="gt-web-page-") as work:
        path=Path(work)/"page"
        try:
            _,mime=await asyncio.wait_for(download_public_media(page,path,2_000_000,allowed_hosts=(host,)),timeout=9)
            if mime not in {"text/html","application/xhtml+xml"}:return []
            return extract_candidates(path.read_text(encoding="utf-8",errors="replace"),page,kind,include_unverified)
        except (OSError,ValueError,TimeoutError,RecursionError):return []
