"""Private, content-addressed visual copies scoped to one owner and project."""
import re

PIN_BUCKET = "temp-assets"
PIN_LIMIT = 20 * 1024 * 1024
UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"

def pin_path(owner: str, project: str, sha256: str) -> str:
    if not re.fullmatch(UUID, owner) or not re.fullmatch(UUID, project) or not re.fullmatch(r"[a-f0-9]{64}", sha256):
        raise ValueError("Invalid visual pin scope")
    return f"visual-pins/{owner.lower()}/{project.lower()}/{sha256}"
