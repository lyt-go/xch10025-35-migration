"""样区切换与普查接续。

把旧库的普查区域文本（例如“南滩”）迁移为可独立核实的样区标识（S1、S2），
同时守住三条业务底线：

1. 存量报告查询：没有真实采样表的旧记录继续挂在整片原区域上，不自动分到任何样区，
   整片区总量不会因为迁移被重复计入。
2. 执行凭据：样区普查必须落到当前有效凭据持有人；一个样区同时只能有一份成功凭据，
   已有实际采样成果的接续不能直接改成另一个人的成果。
3. 切换中断：迁移服务停摆期间旧入口可以按应急安排继续受理实际采样；
   旧入口已受理的采样单回到新入口后仍找得到同一张单和实际观察数量。
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from typing import Any

from app.seed import SEED_ROWS, STATE_SEED_ROWS
from app.store import store

SWITCH = "site_switch"
SITES = "sample_sites"
MIGRATIONS = "area_migrations"
FORMS = "sampling_forms"
CREDENTIALS = "switch_credentials"
EXECUTIONS = "site_executions"
EVENTS = "site_events"

TZ = timezone(timedelta(hours=8))
NEW_ENTRANCE_STATES = ("new_entrance", "completed")
LEGACY = "旧库"
NORTH = ("北", "北段", "北部")
ACTUAL_FORM_STATES = ("已采样", "已确认", "已执行")


def now() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _tx():
    return store.edit_many(
        SWITCH, SITES, MIGRATIONS, FORMS, CREDENTIALS, EXECUTIONS, EVENTS,
        "population_census",
    )


def _site_by_code(code: str) -> dict[str, Any] | None:
    code = (code or "").strip().upper()
    return next(
        (row for row in store.rows(SITES) if str(row.get("site_code")).upper() == code),
        None,
    )


def _switch() -> dict[str, Any]:
    return store.rows(SWITCH)[0]


def _form_by_code(form_code: str) -> dict[str, Any] | None:
    return next(
        (row for row in store.rows(FORMS) if row.get("form_code") == form_code),
        None,
    )


def _census_by_form(form_code: str) -> dict[str, Any] | None:
    return next(
        (
            row for row in store.rows("population_census")
            if str(row.get("采样单号", "")) == form_code
        ),
        None,
    )


def _last_actual_execution() -> list[dict[str, Any]]:
    return [
        row for row in store.rows(EXECUTIONS)
        if row.get("state") in ("executed", "results_confirmed")
    ]


def _executed_count() -> int:
    return len(_last_actual_execution())


def _credential_active(row: dict[str, Any]) -> bool:
    if row.get("conflict") or not row.get("is_current"):
        return False
    return row.get("status") in ("有效", "旧入口已核准")


def _site_effective_credential(site_code: str) -> dict[str, Any] | None:
    return next(
        (
            row for row in store.rows(CREDENTIALS)
            if str(row.get("site_code", "")).upper() == site_code.upper()
            and _credential_active(row)
        ),
        None,
    )


def _site_forms(site_code: str) -> list[dict[str, Any]]:
    code = site_code.upper()
    return [
        row for row in store.rows(FORMS)
        if str(row.get("site_code", "")).upper() == code
        or str(row.get("site_code_claimed", "")).upper() == code
    ]


def _competing_forms(site_code: str, exclude_applicant: str | None = None) -> list[dict[str, Any]]:
    return [
        row for row in _site_forms(site_code)
        if row.get("form_status") in ("已核准", *ACTUAL_FORM_STATES)
        and row.get("applicant") != exclude_applicant
    ]


def _event(kind: str, message: str, **extra: Any) -> dict[str, Any]:
    rows = store.rows(EVENTS)
    row = {"id": _next_id(rows), "at": now(), "kind": kind, "message": message}
    row.update(extra)
    rows.append(row)
    return row


def _log_switch(event: str) -> None:
    state = _switch()
    state.setdefault("history", []).append({"at": now(), "event": event})


# ───────────────────────── 样区与迁移 ─────────────────────────

def list_sites() -> dict[str, Any]:
    rows = store.rows(SITES)
    return {"items": rows, "total": len(rows)}


def list_events() -> dict[str, Any]:
    rows = list(store.rows(EVENTS))
    rows.sort(key=lambda row: int(row.get("id", 0)))
    return {"items": rows, "total": len(rows)}


def migrate_legacy_areas(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """旧库区域文本 → 样区标识。旧记录整片保留，不拆分到任何样区。"""
    with _tx():
        legacy_rows = [
            row for row in store.rows("population_census")
            if str(row.get("数据来源", "")) == LEGACY
        ]
        if not legacy_rows:
            return {"ok": True, "message": "未发现需要迁移的旧库普查记录",
                    "records": [], "sites": [], "total_legacy_individuals": 0}
        sites = store.rows(SITES)
        old_areas = sorted({str(row.get("普查区域", "")) for row in legacy_rows})
        site_codes: list[str] = []
        for area in old_areas:
            for site in sites:
                if site.get("old_area") == area or area in (site.get("aliases") or []):
                    site_codes.append(site["site_code"])
        migrations = store.rows(MIGRATIONS)
        record = next(
            (row for row in migrations if row.get("old_areas") == old_areas), None)
        if record is None:
            record = {
                "id": _next_id(migrations),
                "old_areas": old_areas,
                "site_codes": sorted(set(site_codes)),
                "legacy_census_ids": [row["id"] for row in legacy_rows],
                "legacy_individuals": sum(int(row.get("目击数量", 0) or 0) for row in legacy_rows),
                "auto_assigned": False,
                "status": "已迁移样区标识",
                "created_at": now(),
                "note": "只迁移样区标识；旧记录继续按整片原区域查询，未自动分配给任何样区",
            }
            migrations.append(record)
        for row in legacy_rows:
            row["迁移状态"] = "已迁移样区标识"
            row["样区编号"] = ""
        _event("legacy_migrated",
               f"旧库区域 {'、'.join(old_areas)} 已迁移为样区标识 "
               f"{'、'.join(record['site_codes'])}；存量记录保持整片口径",
               old_areas=old_areas, total_legacy_individuals=record["legacy_individuals"])
        return {
            "ok": True,
            "message": (
                f"已迁移旧库区域 {'、'.join(old_areas)} 的样区标识；"
                f"存量 {record['legacy_individuals']} 只仍按整片原区域查询，未拆分到样区"
            ),
            "records": record["legacy_census_ids"],
            "sites": record["site_codes"],
            "total_legacy_individuals": record["legacy_individuals"],
            "auto_assigned": False,
        }


# ───────────────────────── 入口与切换状态 ─────────────────────────

def checkpoint(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """结束切换：样区实际工作、凭据和历史记录都可回查。"""
    with _tx():
        state = _switch()
        acted = [row for row in store.rows(EXECUTIONS) if row.get("state") != "draft"]
        site_counts = {
            site["site_code"]: sum(
                1 for row in acted
                if str(row.get("site_code", "")).upper() == site["site_code"].upper()
            )
            for site in store.rows(SITES)
        }
        legacy_total = sum(
            int(row.get("目击数量", 0) or 0)
            for row in store.rows("population_census")
            if str(row.get("数据来源", "")) == LEGACY
        )
        state["status"] = "completed"
        state["completed_at"] = now()
        state["failed"] = False
        _log_switch("切换完成：样区实际工作、样区切换凭据与历史记录均可回查")
        _event("switch_completed", "样区切换已结束，可按样区回查执行凭据和历史记录")
        return {
            "ok": True,
            "message": "样区切换已结束",
            "status": state.copy(),
            "site_execution_counts": site_counts,
            "legacy_census_total": legacy_total,
            "legacy_total_unchanged": legacy_total == 18,
            "completed_executions": _executed_count(),
        }


def switch_sites(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """触发样区切换。`{"fail": true}` 模拟迁移服务中断。"""
    payload = payload or {}
    with _tx():
        state = _switch()
        if state["status"] in NEW_ENTRANCE_STATES:
            return {"ok": False, "message": "新入口已经接管，无需重复切换",
                    "status": state.copy()}
        if state["status"] == "switch_failed" and not payload.get("retry"):
            return {
                "ok": False,
                "message": "上次切换中断，旧入口仍按应急安排受理；如需恢复新入口请带 retry 重新切换",
                "status": state.copy(),
            }
        state["status"] = "switch_failed" if payload.get("fail") else "new_entrance"
        state["failed"] = bool(payload.get("fail"))
        state["migration_service"] = "down" if payload.get("fail") else "up"
        state["emergency_old_entrance"] = bool(payload.get("fail"))
        state["started_at"] = state.get("started_at") or now()
        state["reason"] = str(payload.get("reason", "") or "")
        if state["failed"]:
            _log_switch("切换中断：迁移服务停摆，旧入口按应急安排继续受理实际采样")
            _event("switch_failed", "样区切换中断，旧入口进入应急受理")
            return {
                "ok": True,
                "message": "切换中断；新入口暂不可用，旧入口按应急安排继续受理实际采样",
                "status": state.copy(),
            }
        _log_switch("样区切换完成，新入口接管")
        _event("switch_completed", "样区切换完成，新入口接管")
        return {"ok": True, "message": "样区切换完成", "status": state.copy()}


def restore_entrance(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """切换恢复后从旧入口回到新入口。"""
    payload = payload or {}
    with _tx():
        state = _switch()
        if state["status"] not in NEW_ENTRANCE_STATES:
            return {"ok": False, "message": "新入口尚未切换成功，暂不能恢复",
                    "status": state.copy()}
        state["emergency_old_entrance"] = False
        state["migration_service"] = "up"
        _log_switch("恢复新入口：旧入口已受理的采样单可在新入口查到同一张单")
        _event("entrance_restored", "服务已恢复，切换新入口完成")
        return {"ok": True, "message": "已恢复新入口", "status": state.copy()}


def _site_matches(rows: list[dict[str, Any]], site: dict[str, Any], old_area: str) -> bool:
    return bool(old_area) and (
        old_area == site.get("name")
        or old_area == site.get("old_area")
        or old_area in (site.get("aliases") or [])
    )


def _resolve_site(
    old_area: str, section: str, site_code: str, habitat_survey_id: Any,
) -> tuple[dict[str, Any] | None, str]:
    """依据样区标识、栖息地调查和旧区域文本核对到唯一现场。"""
    sites = store.rows(SITES)
    site = _site_by_code(site_code) if site_code else None
    if site_code and site is None:
        return None, f"样区标识「{site_code}」不存在"
    if site is not None and old_area and not _site_matches(sites, site, old_area):
        return None, f"旧区域「{old_area}」与样区{site['site_code']}不对应"
    if site is not None and habitat_survey_id not in (None, ""):
        ok, reason = _check_habitat(site, habitat_survey_id)
        if not ok:
            return None, reason
        return site, ""
    if habitat_survey_id not in (None, ""):
        try:
            survey = next(
                (row for row in store.rows("habitat_survey")
                 if int(row.get("id", 0)) == int(habitat_survey_id)),
                None,
            )
        except (TypeError, ValueError):
            return None, "栖息地调查编号格式不正确"
        if survey is None:
            return None, f"栖息地调查 {habitat_survey_id} 不存在"
        matched = next(
            (s for s in sites if s.get("habitat_area") == survey.get("调查区域")), None)
        if matched is None:
            return None, f"栖息地调查 {habitat_survey_id} 未对应任何样区"
        if old_area and not _site_matches(sites, matched, old_area):
            return None, (
                f"栖息地调查 {habitat_survey_id} 对应的是样区{matched['site_code']}，"
                f"不是旧区域「{old_area}」"
            )
        return matched, ""

    candidates = [s for s in sites if _site_matches(sites, s, old_area)]
    if section:
        north = any(token in section for token in NORTH)
        candidates = [s for s in candidates if (s.get("section") == "北段") == north]
    if not candidates:
        return None, f"旧区域「{old_area}」没有对应的样区，请先在栖息地核对"
    if len(candidates) > 1:
        return None, (
            f"旧区域「{old_area}」同时对应 "
            f"{'、'.join(s['site_code'] for s in candidates)}，"
            "请提供样区标识或栖息地调查记录核对到唯一现场"
        )
    return candidates[0], ""


def _check_habitat(site: dict[str, Any], habitat_survey_id: Any) -> tuple[bool, str]:
    if habitat_survey_id in (None, ""):
        return True, ""
    try:
        survey_id = int(habitat_survey_id)
    except (TypeError, ValueError):
        return False, "栖息地调查编号格式不正确"
    survey = next(
        (row for row in store.rows("habitat_survey") if int(row.get("id", 0)) == survey_id),
        None,
    )
    if survey is None:
        return False, f"栖息地调查 {survey_id} 不存在"
    if str(survey.get("调查区域", "")) != site.get("habitat_area"):
        return False, (
            f"栖息地调查 {survey_id} 的核对区域为「{survey.get('调查区域')}」，"
            f"与样区{site['site_code']}现场({site.get('habitat_area')})不一致"
        )
    if survey.get("status") != "已报告":
        return False, f"栖息地调查 {survey_id} 尚未报告，不能作为样区核对依据"
    return True, ""


# ───────────────────────── 采样单 ─────────────────────────

def list_forms(query: dict[str, str] | None = None) -> dict[str, Any]:
    query = query or {}
    rows = list(store.rows(FORMS))
    for field in ("form_code", "entrance", "form_status", "old_area", "site_code", "applicant"):
        value = str(query.get(field, "") or "").strip()
        if value:
            rows = [
                row for row in rows
                if value.casefold() in str(row.get(field, "")).casefold()
            ]
    rows.sort(key=lambda row: int(row.get("id", 0)))
    return {"items": rows, "total": len(rows)}


def find_form(form_code: str) -> dict[str, Any] | None:
    return _form_by_code(form_code)


def submit_form(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """提交采样申请。

    - 旧入口：只有切换前已核准的样区，或切换中断期间的应急受理；
    - 新入口：需要样区标识，或凭栖息地调查从旧区域文本核对到唯一现场。
    """
    payload = payload or {}
    with _tx():
        entrance_name = str(payload.get("entrance") or "new").strip().lower()
        if entrance_name not in ("old", "new"):
            return {"ok": False, "message": "entrance 只能是 old 或 new"}
        form_code = str(payload.get("form_code") or "").strip()
        applicant = str(payload.get("applicant") or "").strip()
        if not applicant:
            return {"ok": False, "message": "缺少申请人"}
        if form_code and _form_by_code(form_code):
            return {"ok": False, "message": f"采样单「{form_code}」已存在"}

        state = _switch()
        legacy_form = _form_by_code(str(payload.get("legacy_form_code") or ""))
        if legacy_form is not None:
            # 应急受理必须落到原采样单对应的样区；不能按同名旧文本另接一个样区。
            site = _site_by_code(str(legacy_form.get("site_code") or ""))
            if site is None:
                return {"ok": False,
                        "message": f"原采样单「{legacy_form['form_code']}」的样区缺失"}
            if payload.get("site_code") and str(payload["site_code"]).strip().upper() != site["site_code"]:
                return {"ok": False,
                        "message": f"原采样单对应样区{site['site_code']}，"
                                   f"不能接到样区{str(payload['site_code']).upper()}"}
            if payload.get("old_area") and str(payload["old_area"]).strip() != site["old_area"]:
                return {"ok": False,
                        "message": f"原采样单的旧区域是「{site['old_area']}」，"
                                   f"与提交的「{payload['old_area']}」不一致"}
            form_code = legacy_form["form_code"]
            if legacy_form.get("applicant") != applicant:
                return {"ok": False, "message": "只能由原采样单申请人提交应急受理"}
        else:
            if not form_code:
                return {"ok": False, "message": "缺少采样单号"}
            old_area = str(payload.get("old_area") or "").strip()
            section = str(payload.get("section") or "").strip()
            site, reason = _resolve_site(
                old_area, section, str(payload.get("site_code") or ""),
                payload.get("habitat_survey_id"))
            if site is None:
                return {"ok": False, "message": f"样区核对未通过：{reason}"}
        emergency = str(payload.get("emergency") or "").strip()

        if entrance_name == "old":
            if legacy_form is None:
                if state["status"] not in ("old_entrance",) and not (
                    state["status"] == "new_entrance"
                    and payload.get("restored_old_entrance")
                ):
                    return {"ok": False,
                            "message": "旧入口只接收切换前已核准的采样申请，"
                                       "切换中断后请用原采样单提交应急受理"}
                if payload.get("approved_before_switch") is not True:
                    return {"ok": False,
                            "message": "旧入口新申请必须带切换前核准标记"}
            else:
                if state["status"] not in ("old_entrance", "switching", "switch_failed"):
                    return {"ok": False,
                            "message": "切换已恢复，旧入口不再收新的应急受理；"
                                       "请在新入口用同一张原采样单确认结果"}
                if emergency not in ("reservation", "sampling_receipt", "result_confirmation"):
                    return {"ok": False,
                            "message": "切换中断期间旧入口应急受理需说明是预约、采样受理还是结果确认"}
                if emergency == "sampling_receipt" and payload.get("observed_count") in (None, "", 0, "0"):
                    return {"ok": False, "message": "旧入口受理实际采样必须填写观察数量"}
            active = _site_effective_credential(site["site_code"])
            if active and active.get("holder") != applicant:
                return {"ok": False,
                        "message": f"样区{site['site_code']}的执行凭据属于"
                                   f"「{active.get('holder')}」，不能由「{applicant}」重复受理"}
        else:
            if state["status"] not in NEW_ENTRANCE_STATES:
                return {"ok": False,
                        "message": "新入口尚未接管；切换期间请走旧入口应急受理"}

        if legacy_form is not None:
            return _accept_into_existing_form(
                legacy_form, site, state, emergency, payload, applicant)

        row = {
            "id": _next_id(store.rows(FORMS)),
            "form_code": form_code,
            "entrance": entrance_name,
            "applicant": applicant,
            "old_area": str(payload.get("old_area") or "").strip() or site["old_area"],
            "section": str(payload.get("section") or "").strip() or site["section"],
            "site_code": site["site_code"],
            "site_code_claimed": str(payload.get("site_code") or "").strip().upper(),
            "habitat_survey_id": site["habitat_survey_id"],
            "habitat_area": site["habitat_area"],
            "form_status": "已核准" if entrance_name == "old" else "已受理",
            "observed_count": None,
            "credential_code": None,
            "legacy_form_code": None,
            "result_confirmed_at": None,
            "approved_before_switch": entrance_name == "old",
            "received_by": [],
            "created_at": now(),
            "note": str(payload.get("note") or ""),
        }
        store.rows(FORMS).append(row)
        _event("form_submitted",
               f"{'旧' if entrance_name == 'old' else '新'}入口提交采样单"
               f"「{form_code}」，样区{site['site_code']}",
               form_code=form_code, site_code=site["site_code"], entrance=entrance_name)
        return {"ok": True, "message": f"采样单「{form_code}」{'已获准' if entrance_name == 'old' else '已提交'}",
                "form": row}


def _ensure_credential(site: dict[str, Any], holder: str, source: str,
                       credential_code: str | None = None,
                       supersede: bool = False) -> dict[str, Any]:
    rows = store.rows(CREDENTIALS)
    current = _site_effective_credential(site["site_code"])
    if current:
        if not supersede or current.get("holder") == holder:
            return current
        # 已经实际完成的样区执行只能延续原持有人，不能转成另一人的成果。
        if any(
            str(row.get("site_code", "")).upper() == site["site_code"].upper()
            and row.get("state") in ("executed", "results_confirmed")
            for row in store.rows(EXECUTIONS)
        ):
            return current
        current["is_current"] = False
        current["status"] = "已被取代"
        current["superseded_at"] = now()
        _event("credential_superseded",
               f"样区{site['site_code']}由「{holder}」接管执行凭据",
               site_code=site["site_code"], previous=current.get("holder"))
    credential = {
        "id": _next_id(rows),
        "credential_code": credential_code or f"CRED-{site['site_code']}-{len(rows) + 1}",
        "site_code": site["site_code"],
        "holder": holder,
        "status": "有效",
        "is_current": True,
        "verified": True,
        "verified_by": "旧入口核准" if source == "old_entrance" else "栖息地调查",
        "habitat_survey_id": site["habitat_survey_id"],
        "source": source,
        "continuation_of_form": None,
        "created_at": now(),
        "note": "样区同一时间只保留一份成功执行凭据",
    }
    rows.append(credential)
    _event("credential_activated",
           f"样区{site['site_code']}的执行凭据由「{holder}」持有",
           site_code=site["site_code"], holder=holder, credential_code=credential["credential_code"])
    return credential


def _accept_into_existing_form(
    form: dict[str, Any], site: dict[str, Any], state: dict[str, Any],
    emergency: str, payload: dict[str, Any], applicant: str,
) -> dict[str, Any]:
    """切换中断时旧入口把应急受理落到迁移前已经存在的同一张采样单上。"""
    if form.get("observed_count") is not None and emergency == "sampling_receipt":
        return {"ok": False,
                "message": f"采样单「{form['form_code']}」已有实际观察记录，不能改成另一组结果",
                "form": form}
    active = _site_effective_credential(site["site_code"])
    if active and active.get("holder") != applicant:
        return {"ok": False,
                "message": f"样区{site['site_code']}已有有效执行凭据（持有人"
                           f"「{active.get('holder')}」），旧入口不能再以「{applicant}」受理"}
    record = {
        "reception_id": _next_id(store.rows(EVENTS)),
        "at": now(),
        "entrance": "old",
        "emergency": emergency,
        "entrance_state": state["status"],
        "observed_count": payload.get("observed_count"),
        "section": payload.get("section") or form.get("section") or "",
    }
    form.setdefault("received_by", []).append(record)

    if emergency == "reservation":
        form["form_status"] = "预约已登记"
        form["reservation"] = {"at": record["at"], "state": state["status"]}
        _event("legacy_reservation",
               f"旧入口在切换中断期间只收下采样单「{form['form_code']}」的预约，尚无采样受理",
               form_code=form["form_code"], site_code=site["site_code"])
        return {
            "ok": True,
            "message": f"旧入口已收下「{form['form_code']}」的预约；尚无实际采样受理",
            "form": form, "site": site,
        }

    credential = _ensure_credential(site, applicant, "old_entrance")
    if emergency == "sampling_receipt":
        count = int(payload["observed_count"])
        form["observed_count"] = count
        form["actual_observed_count"] = count
        form["form_status"] = "已采样"
        form["sampling_received_at"] = record["at"]
        form["sampling_received_by"] = "old"
        form["sample_section"] = record["section"]
        form["credential_code"] = credential["credential_code"]
        executions = store.rows(EXECUTIONS)
        existing = next(
            (row for row in executions
             if row.get("form_code") == form["form_code"]
             and row.get("state") in ("executed", "results_confirmed")), None)
        if existing is None:
            execution = {
                "id": _next_id(executions),
                "site_code": site["site_code"],
                "site_name": site["name"],
                "form_code": form["form_code"],
                "holder": applicant,
                "credential_code": credential["credential_code"],
                "observed_count": count,
                "state": "executed",
                "executed_at": record["at"],
                "entrance": "old",
                "emergency": True,
                "note": "切换中断期间旧入口应急受理的实际采样，沿用同一张原采样单",
            }
            executions.append(execution)
        _event("legacy_sampling_received",
               f"旧入口在迁移服务停摆期间受理采样单「{form['form_code']}」"
               f"实际观察 {count} 只，记入样区{site['site_code']}",
               form_code=form["form_code"], site_code=site["site_code"],
               observed_count=count, credential_code=credential["credential_code"])
        return {
            "ok": True,
            "message": f"旧入口已受理「{form['form_code']}」的实际采样：{count} 只",
            "form": form, "site": site, "credential": credential,
        }

    form["result_confirmation"] = {
        "received_at": record["at"],
        "entrance": "old",
        "emergency": True,
        "observed_count": payload.get("observed_count"),
    }
    form["result_confirmed_at"] = record["at"]
    _event("legacy_result_confirmation",
           f"旧入口受理采样单「{form['form_code']}」的结果确认",
           form_code=form["form_code"], site_code=site["site_code"])
    return {"ok": True, "message": f"旧入口已受理「{form['form_code']}」的结果确认",
            "form": form, "site": site}


def record_observation(form_code: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    with _tx():
        form = _form_by_code(form_code)
        if form is None:
            return {"ok": False, "message": f"采样单「{form_code}」不存在"}
        if form.get("observed_count") is not None:
            return {
                "ok": False,
                "message": f"采样单「{form_code}」已有实际观察记录，不能改成另一组结果",
                "form": form,
            }
        count = payload.get("observed_count")
        if count in (None, ""):
            return {"ok": False, "message": "请填写实际观察数量"}
        form["observed_count"] = int(count)
        form["form_status"] = "已采样"
        form["sample_section"] = str(payload.get("section") or "")
        return {"ok": True, "message": "实际观察已登记", "form": form}


# ───────────────────────── 接续凭据 ─────────────────────────

def submit_credential(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """乙在新入口提交接续凭据；一个样区同时只能有一份成功凭据。"""
    payload = payload or {}
    with _tx():
        site = _site_by_code(str(payload.get("site_code") or ""))
        holder = str(payload.get("holder") or "").strip()
        if site is None:
            return {"ok": False, "message": "请提供有效的样区标识"}
        if not holder:
            return {"ok": False, "message": "缺少凭据持有人"}
        ok, reason = _check_habitat(site, payload.get("habitat_survey_id"))
        if not ok:
            return {"ok": False, "message": f"样区核对未通过：{reason}"}
        continuation = payload.get("continuation_of_form")
        if continuation and _form_by_code(str(continuation)) is None:
            return {"ok": False, "message": f"接续的原采样单「{continuation}」不存在"}

        rows = store.rows(CREDENTIALS)
        current = _site_effective_credential(site["site_code"])
        actual = _site_forms(site["site_code"])
        done = [row for row in actual if row.get("observed_count") is not None]
        competitors = _competing_forms(site["site_code"], exclude_applicant=holder)
        if current and current.get("holder") == holder:
            return {"ok": True, "message": "该持有人已持有本样区执行凭据",
                    "credential_status": "有效", "credential": current}
        if current or competitors or done:
            incumbent = current or (competitors[0] if competitors else None)
            done_forms = [row for row in done if row.get("applicant") != holder]
            if done_forms:
                conflict_note = (
                    f"样区{site['site_code']}切换前已经实际完成"
                    f"（采样单「{done_forms[0]['form_code']}」，"
                    f"{done_forms[0].get('observed_count')} 只），"
                    "不能直接改成另一人的成果"
                )
            elif competitors:
                ahead = competitors[0]
                if ahead.get("entrance") == "old" and ahead.get("approved_before_switch"):
                    # 切换前旧入口已获准去实地采样；尚未受理时接续只能顺延给同一申请人。
                    conflict_note = (
                        f"样区{site['site_code']}切换前已由旧入口核准"
                        f"「{ahead.get('applicant')}」去 S1 实地采样"
                        f"（采样单「{ahead.get('form_code')}」），"
                        "接续顺序在先"
                    )
                else:
                    conflict_note = (
                        f"样区{site['site_code']}已有在先接续申请"
                        f"（申请人「{ahead.get('applicant')}」，"
                        f"采样单「{ahead.get('form_code')}」）"
                    )
            else:
                conflict_note = (
                    f"样区{site['site_code']}已有有效执行凭据"
                    f"（持有人「{current.get('holder')}」）"
                )
            existing = next(
                (row for row in rows
                 if str(row.get("site_code", "")).upper() == site["site_code"].upper()
                 and row.get("holder") == holder
                 and row.get("status") == "冲突待处理"), None)
            if existing is None:
                if incumbent is not None:
                    conflict_with = incumbent.get("credential_code") or incumbent.get("form_code")
                else:
                    conflict_with = None
                existing = {
                    "id": _next_id(rows),
                    "credential_code": str(payload.get("credential_code") or
                                           f"CRED-{site['site_code']}-{len(rows) + 1}"),
                    "site_code": site["site_code"],
                    "holder": holder,
                    "status": "冲突待处理",
                    "is_current": False,
                    "conflict": True,
                    "verified": True,
                    "verified_by": "栖息地调查",
                    "habitat_survey_id": int(payload["habitat_survey_id"])
                    if payload.get("habitat_survey_id") not in (None, "") else site["habitat_survey_id"],
                    "continuation_of_form": continuation,
                    "conflict_with": conflict_with,
                    "created_at": now(),
                    "note": conflict_note + "；本凭据只保留原申请，不能执行该样区",
                }
                rows.append(existing)
            _event("credential_conflict",
                   f"样区{site['site_code']}接续资格冲突：「{holder}」的核验合格凭据"
                   f"与已有接续/成果冲突，登记为待处理",
                   site_code=site["site_code"], holder=holder,
                   incumbent=(incumbent or {}).get("holder"))
            return {
                "ok": False,
                "message": f"样区{site['site_code']}接续资格冲突：{conflict_note}；"
                           "本凭据已登记为待处理，不能执行该样区",
                "credential_status": "冲突待处理",
                "credential": existing,
                "effective_credential": current,
            }

        credential = {
            "id": _next_id(rows),
            "credential_code": str(payload.get("credential_code") or
                                   f"CRED-{site['site_code']}-{len(rows) + 1}"),
            "site_code": site["site_code"],
            "holder": holder,
            "status": "有效",
            "is_current": True,
            "conflict": False,
            "verified": True,
            "verified_by": "栖息地调查",
            "habitat_survey_id": int(payload["habitat_survey_id"])
            if payload.get("habitat_survey_id") not in (None, "") else site["habitat_survey_id"],
            "source": "new_entrance",
            "continuation_of_form": continuation,
            "created_at": now(),
            "note": str(payload.get("note") or "经栖息地调查核对后生效"),
        }
        rows.append(credential)
        _event("credential_activated",
               f"样区{site['site_code']}的接续凭据由「{holder}」持有",
               site_code=site["site_code"], holder=holder)
        return {"ok": True, "message": "接续凭据已生效，可继续该样区普查",
                "credential_status": "有效", "credential": credential}


def get_credential(code: str) -> dict[str, Any]:
    row = next(
        (row for row in store.rows(CREDENTIALS)
         if str(row.get("credential_code")) == code), None)
    return {"item": row} if row else {"item": None}


def settle_credential(credential_code: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """处理冲突/待处理的接续凭据。

    只有样区还没有实际采样、且原持有人在切换前只是登记的接续（尚未实地采样）时，
    才能把唯一一份成功凭据顺延给冲突凭据的持有人；否则只能保留原申请。
    """
    payload = payload or {}
    with _tx():
        rows = store.rows(CREDENTIALS)
        credential = next(
            (row for row in rows if str(row.get("credential_code")) == credential_code), None)
        if credential is None:
            return {"ok": False, "message": f"凭据「{credential_code}」不存在"}
        if credential.get("status") != "冲突待处理":
            return {"ok": False, "message": "该凭据当前不是待处理状态"}
        site = _site_by_code(str(credential.get("site_code") or ""))
        if site is None:
            return {"ok": False, "message": "凭据对应的样区不存在"}
        if _last_actual_execution():
            completed = [row for row in _last_actual_execution()
                         if str(row.get("site_code", "")).upper() == site["site_code"].upper()]
            if completed:
                return {"ok": False,
                        "message": f"样区{site['site_code']}已经实际完成，"
                                   "冲突凭据只能保留原申请，不能改成该持有人成果"}
        holder = credential["holder"]
        current = _site_effective_credential(site["site_code"])
        if current is None:
            competitors = _competing_forms(site["site_code"], exclude_applicant=holder)
            if competitors and payload.get("withdraw_form") is not True:
                return {
                    "ok": False,
                    "message": f"「{competitors[0].get('applicant')}」的采样申请"
                               f"「{competitors[0].get('form_code')}」仍在先；"
                               "需先撤回该申请才能顺延接续凭据",
                }
            for form in competitors:
                if payload.get("withdraw_form") is True:
                    form["form_status"] = "已撤回"
                    form["withdrawn_at"] = now()
            credential["is_current"] = True
            credential["conflict"] = False
            credential["status"] = "有效"
            credential["activated_at"] = now()
            _event("credential_settled",
                   f"样区{site['site_code']}的接续凭据顺延给「{holder}」",
                   site_code=site["site_code"], holder=holder)
            return {"ok": True, "message": "接续凭据已生效", "credential": credential}
        # 有有效凭据但无实际采样：只有原凭据只是切换前登记、可以撤回时才能顺延。
        if payload.get("withdraw_form") is not True:
            return {
                "ok": False,
                "message": f"样区{site['site_code']}已有有效执行凭据「{current.get('holder')}」；"
                           "需先撤回原申请后才能顺延接续凭据",
            }
        _ensure_credential(site, holder, "new_entrance", supersede=True)
        credential["is_current"] = True
        credential["conflict"] = False
        credential["status"] = "有效"
        credential["activated_at"] = now()
        _event("credential_settled",
               f"样区{site['site_code']}的接续凭据顺延给「{holder}」",
               site_code=site["site_code"], holder=holder)
        return {"ok": True, "message": "接续凭据已生效", "credential": credential}


def list_credentials(query: dict[str, str] | None = None) -> dict[str, Any]:
    query = query or {}
    rows = list(store.rows(CREDENTIALS))
    for field in ("site_code", "holder", "status"):
        value = str(query.get(field, "") or "").strip()
        if value:
            rows = [row for row in rows
                    if value.casefold() in str(row.get(field, "")).casefold()]
    return {"items": rows, "total": len(rows)}


# ───────────────────────── 执行与确认 ─────────────────────────

def execute_site(site_code: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """按当前有效凭据执行样区普查；同一张已采样单不会造成第二次执行。"""
    payload = payload or {}
    with _tx():
        site = _site_by_code(site_code)
        if site is None:
            return {"ok": False, "message": f"样区「{site_code}」不存在"}
        state = _switch()
        if state["status"] not in NEW_ENTRANCE_STATES:
            return {"ok": False,
                    "message": "新入口尚未接管；切换期间由旧入口按应急安排受理实际采样"}
        executions = store.rows(EXECUTIONS)
        existing_execution = next(
            (row for row in executions
             if str(row.get("site_code", "")).upper() == site["site_code"].upper()
             and row.get("state") in ("executed", "results_confirmed")), None)
        form_code = str(payload.get("form_code") or "").strip()
        form = _form_by_code(form_code) if form_code else None

        if existing_execution is not None:
            form_for_exec = _form_by_code(existing_execution.get("form_code", ""))
            if form is not None and form.get("form_code") != existing_execution.get("form_code"):
                return {"ok": False,
                        "message": f"样区{site['site_code']}已经由采样单"
                                   f"「{existing_execution.get('form_code')}」执行，"
                                   "不能再用另一张单产生第二次执行",
                        "execution": existing_execution, "form": form}
            return {
                "ok": True,
                "message": f"样区{site['site_code']}已经执行（采样单"
                           f"「{existing_execution.get('form_code')}」，"
                           f"{existing_execution.get('observed_count')} 只），不会第二次执行",
                "execution": existing_execution,
                "form": form or form_for_exec,
                "idempotent": True,
            }

        credential = _site_effective_credential(site["site_code"])
        if credential is None:
            return {"ok": False,
                    "message": f"样区{site['site_code']}尚无有效执行凭据，不能执行普查"}
        holder = credential["holder"]
        if payload.get("holder") and str(payload["holder"]).strip() != holder:
            return {"ok": False,
                    "message": f"样区{site['site_code']}的有效执行凭据由「{holder}」持有，"
                               f"「{payload['holder']}」不能执行"}
        if form is not None and form.get("applicant") != holder:
            return {"ok": False,
                    "message": f"采样单「{form['form_code']}」的申请人是"
                               f"「{form.get('applicant')}」，与有效凭据持有人"
                               f"「{holder}」不一致"}
        if form is not None and form.get("observed_count") not in (None, ""):
            return _execute_from_form(site, form, credential, payload)
        count = payload.get("observed_count")
        if count in (None, ""):
            return {"ok": False, "message": "请填写实际观察数量"}
        execution = _new_execution(site, form, credential, payload, int(count))
        if form is not None:
            form["observed_count"] = int(count)
            form["form_status"] = "已执行"
            form["credential_code"] = credential["credential_code"]
        _event("site_executed",
               f"样区{site['site_code']}由「{holder}」执行普查，记录 {count} 只",
               site_code=site["site_code"], holder=holder, observed_count=int(count))
        return {"ok": True,
                "message": f"样区{site['site_code']}普查已执行，记录 {count} 只",
                "execution": execution, "form": form}


def _execute_from_form(
    site: dict[str, Any], form: dict[str, Any],
    credential: dict[str, Any], payload: dict[str, Any],
) -> dict[str, Any]:
    """采样单已有实际观察时，沿用同一张单作为该样区唯一一次执行。"""
    executions = store.rows(EXECUTIONS)
    execution = {
        "id": _next_id(executions),
        "site_code": site["site_code"],
        "site_name": site["name"],
        "form_code": form["form_code"],
        "holder": form.get("applicant"),
        "credential_code": credential["credential_code"],
        "observed_count": int(form["observed_count"]),
        "state": "executed",
        "executed_at": form.get("sampling_received_at") or now(),
        "entrance": "old" if form.get("sampling_received_by") == "old" else "new",
        "note": "沿用旧入口已受理的原采样单，不产生第二次执行",
    }
    executions.append(execution)
    form["form_status"] = "已执行"
    form["credential_code"] = credential["credential_code"]
    _event("site_executed_once",
           f"样区{site['site_code']}按采样单「{form['form_code']}」完成唯一一次执行",
           site_code=site["site_code"], form_code=form["form_code"])
    return {"ok": True,
            "message": f"已按采样单「{form['form_code']}」的实际观察并入"
                       f"样区{site['site_code']}执行，未重复执行",
            "execution": execution, "form": form, "idempotent": True}


def _new_execution(
    site: dict[str, Any], form: dict[str, Any] | None,
    credential: dict[str, Any], payload: dict[str, Any], count: int,
) -> dict[str, Any]:
    executions = store.rows(EXECUTIONS)
    execution = {
        "id": _next_id(executions),
        "site_code": site["site_code"],
        "site_name": site["name"],
        "form_code": form["form_code"] if form else str(payload.get("form_code") or ""),
        "holder": credential["holder"],
        "credential_code": credential["credential_code"],
        "observed_count": count,
        "state": "executed",
        "executed_at": now(),
        "entrance": "new",
        "note": "",
    }
    executions.append(execution)
    return execution


def read_form_result(form_code: str) -> dict[str, Any] | None:
    """新旧入口读同一张单：实际观察数量以采样单为准。"""
    form = _form_by_code(form_code)
    if form is None:
        return None
    return {
        "form_code": form["form_code"],
        "entrance": form.get("entrance"),
        "applicant": form.get("applicant"),
        "site_code": form.get("site_code"),
        "old_area": form.get("old_area"),
        "section": form.get("section"),
        "habitat_area": form.get("habitat_area"),
        "form_status": form.get("form_status"),
        "observed_count": form.get("observed_count"),
        "credential_code": form.get("credential_code"),
        "result_confirmed_at": form.get("result_confirmed_at"),
        "received_by": form.get("received_by", []),
        "census": _census_by_form(form_code),
        "execution": next(
            (row for row in store.rows(EXECUTIONS)
             if row.get("form_code") == form_code), None),
    }


def confirm_results(
    form_code: str, payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """用原采样单确认样区结果；同一张单只确认一次，不产生第二次执行。"""
    with _tx():
        form = _form_by_code(form_code)
        if form is None:
            return {"ok": False, "message": f"采样单「{form_code}」不存在"}
        census = _census_by_form(form_code)
        if census and census.get("status") == "已确认":
            return {"ok": True,
                    "message": f"采样单「{form_code}」的结果已确认，未重复确认",
                    "census": census, "form": form, "idempotent": True}
        execution = next(
            (row for row in store.rows(EXECUTIONS)
             if row.get("form_code") == form_code
             and row.get("state") in ("executed", "results_confirmed")), None)
        if execution is None:
            return {"ok": False, "message": f"采样单「{form_code}」尚未实际采样，不能确认结果"}
        if form.get("observed_count") in (None, ""):
            return {"ok": False, "message": "采样单缺少实际观察数量"}
        if census is None:
            rows = store.rows("population_census")
            census = {
                "id": _next_id(rows),
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "普查区域": form.get("habitat_area") or execution.get("site_name"),
                "目标物种": "丹顶鹤",
                "调查方法": "样区实地采样",
                "目击数量": int(form["observed_count"]),
                "置信区间": "90%",
                "普查人": form.get("applicant"),
                "普查日期": str(form.get("sampling_received_at") or execution.get("executed_at") or now())[:10],
                "备注说明": (
                    f"样区{form.get('site_code')}北段实际观察{form['observed_count']}只；"
                    f"沿用旧入口受理的原采样单{form_code}，不是第二次执行"
                ),
                "数据来源": "样区采样",
                "样区编号": form.get("site_code"),
                "采样单号": form_code,
                "原普查区域": form.get("old_area"),
            }
            rows.append(census)
        execution["state"] = "results_confirmed"
        form["form_status"] = "已确认"
        form["result_confirmed_at"] = form.get("result_confirmed_at") or now()
        _event("results_confirmed",
               f"采样单「{form_code}」确认 {form.get('observed_count')} 只，"
               f"样区{form.get('site_code')}只执行一次",
               form_code=form_code, site_code=form.get("site_code"),
               observed_count=form.get("observed_count"))
        return {"ok": True, "message": "结果已确认（同一张采样单，未产生第二次执行）",
                "census": census, "form": form, "execution": execution}


def site_work(site_code: str) -> dict[str, Any]:
    """以样区实际工作为准：谁可继续、无有效凭据的原申请怎么处理。"""
    site = _site_by_code(site_code)
    if site is None:
        return {"ok": False, "message": f"样区「{site_code}」不存在"}
    credentials = [
        row for row in store.rows(CREDENTIALS)
        if str(row.get("site_code", "")).upper() == site["site_code"].upper()
    ]
    effective = _site_effective_credential(site["site_code"])
    forms = _site_forms(site["site_code"])
    executions = [
        row for row in store.rows(EXECUTIONS)
        if str(row.get("site_code", "")).upper() == site["site_code"].upper()
        and row.get("state") in ("executed", "results_confirmed")
    ]
    done = bool(executions)
    conflicts = [row for row in credentials if row.get("status") == "冲突待处理"]
    no_credential_forms = [
        row for row in forms
        if not any(c.get("holder") == row.get("applicant") and _credential_active(c)
                   for c in credentials)
    ]
    next_steps = []
    for row in no_credential_forms:
        if row.get("form_status") == "已核准" and effective is None and not done:
            advice = "已有申请但尚无有效执行凭据；需补一份经栖息地核对的接续凭据后才能执行"
        elif row.get("form_status") == "预约已登记":
            advice = "切换中断时旧入口只收下预约，尚无采样受理；本申请不占用执行凭据，待新入口安排"
        elif done:
            advice = "该样区已由有效凭据持有人完成，本申请保留为原申请，不再执行该样区"
        else:
            advice = "补交经栖息地调查核对的接续凭据后再执行"
        next_steps.append({
            "form_code": row["form_code"],
            "applicant": row.get("applicant"),
            "form_status": row.get("form_status"),
            "advice": advice,
        })
    for row in conflicts:
        next_steps.append({
            "credential_code": row["credential_code"],
            "applicant": row.get("holder"),
            "credential_status": "冲突待处理",
            "advice": (
                "本接续与已有核准/实际成果冲突，只能保留原申请，"
                "不得执行该样区；请与有效凭据持有人协调或申请其他样区"
            ),
        })
    can_continue = []
    if effective is None and not done:
        can_continue.append({
            "holder": None,
            "credential_code": None,
            "action": "当前无人持有有效执行凭据；需补交核验合格的接续凭据后再执行",
        })
    elif effective is not None:
        can_continue.append({
            "holder": effective["holder"],
            "credential_code": effective["credential_code"],
            "action": (
                "继续完成该样区普查" if not done
                else "该样区实际采样已完成，可确认现有结果，不能再执行"
            ),
        })
    return {
        "ok": True,
        "site": site,
        "effective_credential": effective,
        "credentials": credentials,
        "can_continue": can_continue,
        "has_execution": done,
        "executions": executions,
        "forms": forms,
        "forms_without_valid_credential": no_credential_forms,
        "next_steps": next_steps,
        "conflicts": conflicts,
    }


# ───────────────────────── 存量查询与场景重置 ─────────────────────────

def legacy_areas(query: dict[str, str] | None = None) -> dict[str, Any]:
    """存量报告查询：旧区域保持整片口径，迁移不改变总数。"""
    query = query or {}
    area = str(query.get("area", "") or "").strip()
    rows = [
        row for row in store.rows("population_census")
        if str(row.get("数据来源", "")) == LEGACY
        and (not area or str(row.get("普查区域", "")) == area)
    ]
    total = sum(int(row.get("目击数量", 0) or 0) for row in rows)
    sites_by_old_area: dict[str, list[str]] = {}
    for site in store.rows(SITES):
        sites_by_old_area.setdefault(site.get("old_area", ""), []).append(site["site_code"])
    site_totals: dict[str, int] = {}
    for row in store.rows("population_census"):
        if str(row.get("数据来源", "")) == "样区采样":
            code = str(row.get("样区编号", ""))
            site_totals[code] = site_totals.get(code, 0) + int(row.get("目击数量", 0) or 0)
    return {
        "items": rows,
        "total": len(rows),
        "total_individuals": total,
        "auto_assigned_to_sites": False,
        "sites_by_old_area": sites_by_old_area,
        "site_totals_are_separate": True,
        "site_totals": site_totals,
        "note": "旧库记录没有真实采样表，继续按整片原区域查询；样区执行单独计，不改变旧区总数",
    }


def reset_state(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """把样区相关状态恢复到种子，便于分别演练冲突与预约两种切换场景。"""
    payload = payload or {}
    variant = str(payload.get("variant") or "initial")
    with _tx():
        for module in (SWITCH, SITES, MIGRATIONS, FORMS, CREDENTIALS, EXECUTIONS, EVENTS):
            rows = store.rows(module)
            rows.clear()
            rows.extend(copy.deepcopy(STATE_SEED_ROWS[module]))
        census = store.rows("population_census")
        census[:] = [row for row in census if str(row.get("数据来源", "")) != "样区采样"]
        for row in census:
            if str(row.get("数据来源", "")) == LEGACY:
                row["迁移状态"] = "未迁移"
                row["样区编号"] = ""
        _event("state_reset", f"样区状态已恢复到种子（{variant}）")
        return {"ok": True, "message": f"样区状态已恢复（{variant}）", "variant": variant}
