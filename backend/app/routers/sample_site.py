"""样区切换与接续凭据接口。

与18个业务模块的通用资源路由分开：这里的对象是样区、采样单、接续凭据、
样区执行和存量区域查询，不混入业务模块列表。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from app.services import sample_site

router = APIRouter(prefix="/api/sample", tags=["样区切换"])


def _payload(body: dict[str, Any] | None) -> dict[str, Any]:
    return body or {}


@router.get("/sample-sites")
def list_sample_sites() -> dict[str, Any]:
    return sample_site.list_sites()


@router.post("/legacy-census/migrate")
def migrate_legacy_areas(body: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    """把旧库普查区域文本迁移为样区标识，存量记录保持整片口径。"""
    return sample_site.migrate_legacy_areas(_payload(body))


@router.get("/legacy-census")
def legacy_areas(area: str | None = None) -> dict[str, Any]:
    """存量报告查询：整片原区域，不自动拆分到样区。"""
    return sample_site.legacy_areas({"area": area or ""})


@router.get("/site-switch")
def site_switch() -> dict[str, Any]:
    return {"status": sample_site._switch().copy()}


@router.post("/site-switch/trigger")
def trigger_switch(body: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    """触发样区切换；fail=true 模拟迁移服务中断。"""
    return sample_site.switch_sites(_payload(body))


@router.post("/site-switch/fail")
def fail_switch(body: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    """模拟切换中断：迁移服务停摆，旧入口按应急安排继续受理实际采样。"""
    payload = _payload(body)
    payload.update({"fail": True, "retry": True})
    return sample_site.switch_sites(payload)


@router.post("/site-switch/resume")
def resume_switch(body: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    """从中断状态重新切换，恢复新入口。"""
    payload = _payload(body)
    payload.update({"retry": True})
    return sample_site.switch_sites(payload)


@router.post("/site-switch/restore-entrance")
def restore_entrance(body: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    return sample_site.restore_entrance(_payload(body))


@router.post("/site-switch/checkpoint")
def checkpoint(body: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    """结束切换，并回查历史记录与样区执行情况。"""
    return sample_site.checkpoint(_payload(body))


@router.get("/site-switch/history")
def switch_history() -> dict[str, Any]:
    return {
        "status": sample_site._switch().copy(),
        "events": sample_site.list_events()["items"],
    }


@router.get("/sample-forms")
def list_sampling_forms(
    form_code: str | None = None,
    entrance: str | None = None,
    form_status: str | None = None,
    old_area: str | None = None,
    site_code: str | None = None,
    applicant: str | None = None,
) -> dict[str, Any]:
    return sample_site.list_forms({
        "form_code": form_code or "",
        "entrance": entrance or "",
        "form_status": form_status or "",
        "old_area": old_area or "",
        "site_code": site_code or "",
        "applicant": applicant or "",
    })


@router.get("/sample-forms/{form_code}")
def get_sampling_form(form_code: str) -> dict[str, Any]:
    form = sample_site.find_form(form_code)
    if form is None:
        raise HTTPException(status_code=404, detail=f"采样单「{form_code}」不存在")
    census = sample_site._census_by_form(form_code)
    return {"form": form, "census": census}


@router.post("/sample-forms")
def submit_sampling_form(body: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    """提交采样申请；旧入口应急受理用 legacy_form_code 落到原采样单。"""
    return sample_site.submit_form(_payload(body))


@router.post("/sample-forms/{form_code}/observation")
def record_observation(
    form_code: str, body: dict[str, Any] | None = Body(default=None),
) -> dict[str, Any]:
    return sample_site.record_observation(form_code, _payload(body))


@router.get("/sample-forms/{form_code}/result")
def read_result(form_code: str) -> dict[str, Any]:
    """新旧入口读同一张单：实际观察数量只认采样单上的记录。"""
    result = sample_site.read_form_result(form_code)
    if result is None:
        raise HTTPException(status_code=404, detail=f"采样单「{form_code}」不存在")
    return result


@router.post("/sample-forms/{form_code}/confirm")
def confirm_result(
    form_code: str, body: dict[str, Any] | None = Body(default=None),
) -> dict[str, Any]:
    """用原采样单确认样区结果，同一张单不会产生第二次执行。"""
    return sample_site.confirm_results(form_code, _payload(body))


@router.get("/site-credentials")
def list_site_credentials(
    site_code: str | None = None,
    holder: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    return sample_site.list_credentials({
        "site_code": site_code or "", "holder": holder or "", "status": status or "",
    })


@router.get("/site-credentials/{credential_code}")
def get_site_credential(credential_code: str) -> dict[str, Any]:
    result = sample_site.get_credential(credential_code)
    if result["item"] is None:
        raise HTTPException(status_code=404, detail=f"凭据「{credential_code}」不存在")
    return result


@router.post("/site-credentials")
def submit_site_credential(body: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    """乙在新入口提交接续凭据；经栖息地调查核对，同一时间只保留一份成功凭据。"""
    return sample_site.submit_credential(_payload(body))


@router.post("/site-credentials/{credential_code}/settle")
def settle_site_credential(
    credential_code: str, body: dict[str, Any] | None = Body(default=None),
) -> dict[str, Any]:
    """处理冲突或待处理的接续凭据；有实际采样成果时不能改成果。"""
    return sample_site.settle_credential(credential_code, _payload(body))


@router.post("/sample-sites/{site_code}/execute")
def execute_site(
    site_code: str, body: dict[str, Any] | None = Body(default=None),
) -> dict[str, Any]:
    return sample_site.execute_site(site_code, _payload(body))


@router.get("/sample-sites/{site_code}/work")
def site_work(site_code: str) -> dict[str, Any]:
    """从样区实际工作回查：谁可以继续完成普查，谁还没有有效凭据。"""
    result = sample_site.site_work(site_code)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result


@router.post("/site-switch/reset")
def reset_site_state(body: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    """恢复样区状态，便于分别演练冲突与预约两种场景。"""
    return sample_site.reset_state(_payload(body))
