from fastapi import APIRouter
from pydantic import BaseModel

from autochannel import __version__

router = APIRouter(prefix="/system", tags=["system"])


class VersionOut(BaseModel):
    version: str


@router.get("/version", response_model=VersionOut)
async def get_version() -> VersionOut:
    return VersionOut(version=__version__)
