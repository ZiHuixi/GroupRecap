"""Member addressing and cards; facts are never duplicated on disk."""
from __future__ import annotations
import uuid
from typing import Any, Dict, Mapping, Optional
from fastapi import APIRouter, Request
from ..view import addressing as persons_module
from ..view.personal import personal
from ..view.roster import summary
from .analysis import _load
from .system import _database, _bad, _json_body
router = APIRouter(prefix="/api")
ADDRESS_KEY_SETTING = "person_addressing"
DEFAULT_ADDRESSING = "uin"
def _addressing_choice(request: Optional[Request] = None) -> Dict[str, str]:
    """当前选的寻址档 + 密钥。读不出来就当 uin 档（默认）。"""

    try:
        stored = _database(request).get_setting(ADDRESS_KEY_SETTING, {})
    except Exception:  # noqa: BLE001
        return {"addressing": DEFAULT_ADDRESSING, "hmac_key": ""}
    if not isinstance(stored, Mapping):
        return {"addressing": DEFAULT_ADDRESSING, "hmac_key": ""}
    mode = str(stored.get("addressing") or DEFAULT_ADDRESSING)
    if mode not in persons_module.ADDRESS_MODES:
        mode = DEFAULT_ADDRESSING
    return {"addressing": mode, "hmac_key": str(stored.get("hmac_key") or "")}


def _save_addressing_choice(
    mode: str, hmac_key: str = "", request: Optional[Request] = None
) -> Dict[str, str]:
    """存寻址档。hmac 档第一次用时自动生成一把随机密钥并**复用**它。

    为什么复用而不是每次导出新生成：密钥一换，之前导出的包里那批地址就全
    查不出来了 —— 用户会以为「升级后个人页坏了」。密钥是这份安装的资产。
    """

    if mode not in persons_module.ADDRESS_MODES:
        mode = DEFAULT_ADDRESSING
    current = _addressing_choice(request)
    key = str(hmac_key or "").strip()
    if mode == "hmac" and not key:
        key = current.get("hmac_key") or ""
    if mode == "hmac" and not key:
        key = uuid.uuid4().hex + uuid.uuid4().hex
    if mode != "hmac":
        key = current.get("hmac_key") or ""
    payload = {"addressing": mode, "hmac_key": key}
    _database(request).set_setting(ADDRESS_KEY_SETTING, payload)
    return payload


@router.get("/settings/member-addressing")
async def read_addressing(request: Request) -> Dict[str, Any]:
    """个人页寻址档（设置页与导出前都用它显示当前选的是哪一档）。"""

    choice = _addressing_choice(request)
    return {
        "addressing": choice["addressing"],
        "modes": list(persons_module.ADDRESS_MODES),
        "has_key": bool(choice["hmac_key"]),
    }


@router.post("/settings/member-addressing")
async def write_addressing(request: Request) -> Dict[str, Any]:
    """改个人页寻址档。hmac 档第一次开启时自动生成密钥并复用。"""

    body = await _json_body(request)
    mode = str((body.get("addressing") if isinstance(body, Mapping) else "") or "").strip()
    if mode not in persons_module.ADDRESS_MODES:
        raise _bad("寻址方式只能是 %s 之一" % " / ".join(persons_module.ADDRESS_MODES), 400)
    saved = _save_addressing_choice(mode, request=request)
    return {
        "addressing": saved["addressing"],
        "modes": list(persons_module.ADDRESS_MODES),
        "has_key": bool(saved["hmac_key"]),
    }


def _member_analysis(analysis_id, request):
    choice = _addressing_choice(request)
    return persons_module.addressed(_load(request, analysis_id), address=choice["addressing"], hmac_key=choice["hmac_key"])


@router.get("/analysis/{analysis_id}/members")
def list_members(analysis_id: str, request: Request):
    snapshot = _member_analysis(analysis_id, request)
    return dict(persons_module.members(snapshot), group=summary(snapshot))


@router.get("/analysis/{analysis_id}/members/{address}")
def get_member(analysis_id: str, address: str, request: Request):
    snapshot = _member_analysis(analysis_id, request)
    member = next((row for row in snapshot["roster"] if row.get("address") == address), None)
    if member is None:
        raise _bad("这份报告里没有这个人", 404)
    return personal(snapshot, member["pid"])


@router.post("/analysis/{analysis_id}/members/lookup")
async def lookup_member(analysis_id: str, request: Request):
    body = await _json_body(request)
    token = str(body.get("uin") or "").strip()
    if not token:
        raise _bad("请输入 QQ 号", 400)
    snapshot = _member_analysis(analysis_id, request)
    choice = _addressing_choice(request)
    try:
        address = persons_module.address_for_input(token, address=snapshot["addressing"], hmac_key=choice["hmac_key"])
    except ValueError as error:
        raise _bad(str(error), 400) from None
    member = next((row for row in snapshot["roster"] if row.get("address") == address), None)
    if member is None:
        raise _bad("这份报告里没有这个人", 404)
    return personal(snapshot, member["pid"])
