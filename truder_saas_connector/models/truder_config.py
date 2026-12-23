# -*- coding: utf-8 -*-
import json
import hmac
import time
import base64
import hashlib
import logging
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timedelta
from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class TruderConfig(models.Model):
    _name = "truder.config"
    _description = "Truder SaaS Cloud Connection Instance"
    _order = "id desc"

    name = fields.Char(string="اسم اتصال المنشأة", required=True, default="Truder SaaS Cloud Production")
    company_id = fields.Many2one("res.company", string="الشركة في أودو", required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)

    api_base_url = fields.Char(
        string="رابط بوابة Truder API",
        required=True,
        default="https://api.trudersaas.com",
        help="الرابط الأساسي لبوابة الربط السحابية (https://api.trudersaas.com)"
    )
    company_code = fields.Char(string="كود المنشأة (TR-XXXXXX)")
    access_key = fields.Char(string="مفتاح الوصول (Access Key)", required=True)
    secret_token = fields.Char(string="رمز الأمان السري (Secret Token)", required=True)

    sync_branches = fields.Boolean(string="مزامنة الفروع والنطاقات الجغرافية", default=True)
    sync_cost_centers = fields.Boolean(string="مزامنة مراكز التكلفة والمشاريع التحليلية (Cost Centers)", default=True)
    cost_expense_account_code = fields.Char(string="كود حساب مصروف رواتب المشاريع (مدين)")
    cost_payable_account_code = fields.Char(string="كود حساب الرواتب المستحقة (دائن)")
    cost_period_from = fields.Date(string="من تاريخ (قيد المشاريع)", default=lambda self: fields.Date.today().replace(day=1))
    cost_period_to = fields.Date(string="إلى تاريخ (قيد المشاريع)", default=fields.Date.context_today)
    sync_shifts = fields.Boolean(string="مزامنة الشفتات وجداول الدوام", default=True)
    sync_employees = fields.Boolean(string="مزامنة وربط ملفات الموظفين (360)", default=True)
    sync_attendance = fields.Boolean(string="ترحيل البصمات مع صور الكاميرا والموقع", default=True)
    sync_attendance_photos = fields.Boolean(string="تحميل صور كاميرا التبصيم داخل أودو", default=True)
    sync_leaves = fields.Boolean(string="سحب الإجازات اليومية (بالأيام)", default=True)
    sync_excuses = fields.Boolean(string="سحب الاستئذانات الساعية وأعذار البصمة", default=True)

    sync_loans = fields.Boolean(string="مزامنة السلف والقروض المالية", default=True)
    sync_custody_assets = fields.Boolean(string="مزامنة العهد العينية والأصول", default=True)
    sync_custody_finance = fields.Boolean(string="مزامنة العهد المالية والمصروفات", default=True)
    sync_tasks = fields.Boolean(string="مزامنة المهام والتكليفات الميدانية", default=True)
    auto_create_hr_leave = fields.Boolean(string="ترحيل الإجازات اليومية المعتمدة لتقويم hr.leave تلقائياً", default=False)

    lookback_days = fields.Integer(string="نطاق السحب الزمني للبصمات (بالأيام)", default=14)
    connection_state = fields.Selection([
        ("draft", "غير مختبر"),
        ("connected", "متصل وموثق (Zero-Trust OK)"),
        ("error", "خطأ في الاتصال"),
    ], string="حالة الربط", default="draft", readonly=True)

    last_sync_at = fields.Datetime(string="آخر مزامنة ناجحة", readonly=True)
    last_status_note = fields.Text(string="ملخص آخر عملية", readonly=True)

    total_synced_attendances = fields.Integer(string="البصمات المرحلة", compute="_compute_stats")
    total_synced_photos = fields.Integer(string="بصمات موثقة بالكاميرا", compute="_compute_stats")
    total_synced_branches = fields.Integer(string="الفروع الجغرافية", compute="_compute_stats")
    total_synced_shifts = fields.Integer(string="الشفتات المربوطة", compute="_compute_stats")
    total_synced_leaves = fields.Integer(string="الإجازات اليومية", compute="_compute_stats")
    total_synced_excuses = fields.Integer(string="الاستئذانات والأعذار", compute="_compute_stats")

    def _compute_stats(self):
        Att = self.env["hr.attendance"].sudo()
        Br = self.env["truder.branch"].sudo()
        Sh = self.env["truder.shift"].sudo()
        Lv = self.env["truder.leave"].sudo()
        Ex = self.env["truder.excuse"].sudo()
        for rec in self:
            rec.total_synced_attendances = Att.search_count([("truder_event_id", "!=", False)])
            rec.total_synced_photos = Att.search_count([("truder_has_photo", "=", True)])
            rec.total_synced_branches = Br.search_count([("config_id", "=", rec.id)])
            rec.total_synced_shifts = Sh.search_count([("config_id", "=", rec.id)])
            rec.total_synced_leaves = Lv.search_count([("config_id", "=", rec.id)])
            rec.total_synced_excuses = Ex.search_count([("config_id", "=", rec.id)])

    def _build_security_headers(self, method, path, body_bytes=b""):
        self.ensure_one()
        ak = (self.access_key or "").strip()
        st = (self.secret_token or "").strip()
        if not ak or not st:
            raise UserError(_("يرجى إدخال Access Key و Secret Token أولاً."))

        ts = str(int(time.time()))
        body_hash = hashlib.sha256(body_bytes or b"").hexdigest()
        signing_payload = f"{ts}.{method.upper()}.{path}.{body_hash}".encode("utf-8")
        signature = hmac.new(st.encode("utf-8"), signing_payload, hashlib.sha256).hexdigest()

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "TruderSaaS-Odoo-Connector/2.0",
            "X-Truder-Api-Key": ak,
            "X-Truder-Access-Key": ak,
            "X-Truder-Secret-Token": st,
            "Authorization": f"Bearer {ak}",
            "X-Truder-Timestamp": ts,
            "X-Truder-Signature": signature,
        }
        if self.company_code:
            headers["X-Truder-Company-Code"] = self.company_code.strip()
        return headers

    def _api_request(self, method, endpoint_path, params=None, payload=None, log_category="system", silent_404=False):
        self.ensure_one()
        t0 = time.time()
        base = (self.api_base_url or "https://api.trudersaas.com").strip().rstrip("/")
        path = "/" + endpoint_path.lstrip("/")
        if params:
            clean_params = {k: v for k, v in params.items() if v is not None and v != ""}
            if clean_params:
                path = f"{path}?{urllib.parse.urlencode(clean_params)}"

        url = f"{base}{path}"
        body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else b""
        headers = self._build_security_headers(method, path, body_bytes)

        req = urllib.request.Request(url, data=(body_bytes if method.upper() in ("POST", "PUT", "PATCH") else None), headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=35) as resp:
                raw = resp.read().decode("utf-8") or "{}"
                status_code = resp.getcode()
                data = json.loads(raw)
                ms = int((time.time() - t0) * 1000)
                self._write_log(log_category, endpoint_path, "success", status_code, ms, f"HTTP {status_code} OK")
                return data
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8")[:500]
            except Exception:
                err_body = str(e)
            ms = int((time.time() - t0) * 1000)
            if silent_404 and e.code == 404:
                return {"success": False, "status": 404, "data": []}
            self._write_log(log_category, endpoint_path, "error", e.code, ms, f"HTTP {e.code}: {err_body}")
            raise UserError(_("رفضت بوابة Truder SaaS الطلب (HTTP %s) - %s") % (e.code, err_body))
        except Exception as ex:
            ms = int((time.time() - t0) * 1000)
            self._write_log(log_category, endpoint_path, "error", 0, ms, str(ex))
            raise UserError(_("تعذر الاتصال بسحابة Truder SaaS - %s") % str(ex))

    def _download_image_b64(self, photo_val):
        if not photo_val:
            return False
        s = str(photo_val).strip()
        if not s:
            return False
        raw_bytes = None
        if s.startswith("data:image") and "," in s:
            try:
                raw_bytes = base64.b64decode(s.split(",", 1)[1])
            except Exception:
                return False
        else:
            if not s.startswith("http://") and not s.startswith("https://"):
                base = (self.api_base_url or "https://api.trudersaas.com").strip().rstrip("/")
                s = f"{base}/{s.lstrip('/')}"
            if "/api/public/attendance-selfies/" in s:
                s = s.replace("/api/public/attendance-selfies/", "/api/external/v1/public-photo-jpeg/")
            try:
                req = urllib.request.Request(
                    s,
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
                        "Accept": "image/jpeg,image/png,image/*,*/*;q=0.8",
                    },
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    raw_bytes = resp.read()
            except Exception as img_err:
                _logger.warning("Truder photo fetch failed (%s): %s", s, img_err)
                return False

        if not raw_bytes or len(raw_bytes) <= 64:
            return False

        try:
            import io
            from PIL import Image
            im = Image.open(io.BytesIO(raw_bytes))
            if im.format != "JPEG":
                im = im.convert("RGB")
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=88)
                raw_bytes = buf.getvalue()
        except Exception:
            pass

        return base64.b64encode(raw_bytes).decode("ascii")

    def _write_log(self, category, endpoint, status, http_code, duration_ms, message):
        try:
            self.env["truder.sync.log"].sudo().create({
                "config_id": self.id,
                "category": category,
                "endpoint": endpoint,
                "status": status,
                "http_code": http_code,
                "duration_ms": duration_ms,
                "message": message,
            })
        except Exception:
            pass

    @staticmethod
    def _extract_rows(resp, candidate_keys):
        if isinstance(resp, list):
            return resp
        if not isinstance(resp, dict):
            return []
        for k in candidate_keys:
            val = resp.get(k)
            if isinstance(val, list):
                return val
        data = resp.get("data")
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for k in candidate_keys:
                if isinstance(data.get(k), list):
                    return data.get(k)
        return []

    @staticmethod
    def _parse_iso_dt(val):
        if not val:
            return False
        s = str(val).strip().replace("T", " ").replace("Z", "")
        if "+" in s:
            s = s.split("+")[0].strip()
        if "." in s:
            s = s.split(".")[0].strip()
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                dt = datetime.strptime(s, fmt)
                return fields.Datetime.to_string(dt)
            except ValueError:
                continue
        return False

    def action_test_connection(self):
        self.ensure_one()
        self._api_request("GET", "/api/external/v1/employees", params={"limit": 1}, log_category="auth")
        self.write({
            "connection_state": "connected",
            "last_status_note": f"✅ الاتصال ناجح وموثق بمعيار Zero-Trust ({fields.Datetime.now()})",
        })
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("اتصال ناجح — Truder SaaS"),
                "message": _("تم التحقق من Access Key + Secret Token وتوثيق المنشأة بنجاح!"),
                "type": "success",
                "sticky": False,
            },
        }

    def _push_odoo_branches_to_cloud(self, branches):
        self.ensure_one()
        if not branches:
            return 0
        payload = []
        for br in branches:
            payload.append({
                "odoo_id": br.id,
                "external_id": br.external_id or "",
                "name": br.name,
                "code": br.code or "",
                "latitude": br.latitude,
                "longitude": br.longitude,
                "geofence_radius": br.geofence_radius,
                "address": br.address or "",
                "is_active": bool(br.active),
                "is_project_site": bool(br.is_project_site),
                "cost_center_code": br.cost_center_code or "",
                "cost_center_name": br.cost_center_name or "",
                "odoo_analytic_id": br.odoo_analytic_id or 0,
            })
        resp = self._api_request("POST", "/api/external/v1/branches/sync", payload={"branches": payload}, log_category="branches")
        for r in (resp.get("results") or []):
            oid = r.get("odoo_id")
            ext = str(r.get("external_id") or "").strip()
            if oid and ext:
                rec = self.env["truder.branch"].with_context(active_test=False, truder_skip_cloud_push=True).sudo().browse(int(oid)).exists()
                if rec and rec.external_id != ext:
                    rec.write({"external_id": ext})
        return len(resp.get("results") or [])

    def action_sync_branches(self):
        self.ensure_one()
        Branch = self.env["truder.branch"].with_context(active_test=False, truder_skip_cloud_push=True).sudo()
        dirty_dom = [("company_id", "in", [self.company_id.id, False])]
        if self.last_sync_at:
            dirty_dom = ["|", ("external_id", "=", False), ("write_date", ">=", fields.Datetime.to_string(self.last_sync_at - timedelta(minutes=10)))] + dirty_dom
        dirty_brs = Branch.search(dirty_dom)
        if dirty_brs:
            self._push_odoo_branches_to_cloud(dirty_brs)

        pulled = 0
        resp = self._api_request("GET", "/api/external/v1/branches", log_category="branches", silent_404=True)
        rows = self._extract_rows(resp, ["branches", "locations", "items", "rows"])
        for row in rows:
            ext_id = str(row.get("id") or row.get("branch_id") or row.get("code") or "").strip()
            if not ext_id:
                continue
            vals = {
                "config_id": self.id,
                "company_id": self.company_id.id,
                "external_id": ext_id,
                "name": row.get("name") or row.get("branch_name") or f"Branch {ext_id}",
                "code": row.get("code") or ext_id,
                "latitude": float(row.get("latitude") or row.get("lat") or 0.0),
                "longitude": float(row.get("longitude") or row.get("lng") or row.get("lon") or 0.0),
                "geofence_radius": int(float(row.get("radius") or row.get("geofence_radius") or 150)),
                "address": row.get("address") or row.get("city") or "",
                "active": bool(row.get("is_active", row.get("active", True))),
                "is_project_site": bool(row.get("is_project_site", False)),
                "cost_center_code": str(row.get("cost_center_code") or "").strip(),
                "cost_center_name": str(row.get("cost_center_name") or "").strip(),
                "odoo_analytic_id": int(row.get("odoo_analytic_id") or 0),
            }
            existing = Branch.search([("external_id", "=", ext_id), ("company_id", "in", [self.company_id.id, False])], limit=1)
            if existing:
                existing.with_context(truder_skip_cloud_push=True).write(vals)
            else:
                Branch.with_context(truder_skip_cloud_push=True).create(vals)
            pulled += 1
        return pulled

    def _push_odoo_shifts_to_cloud(self, shifts):
        self.ensure_one()
        if not shifts:
            return 0
        payload = []
        for sh in shifts:
            payload.append({
                "odoo_id": sh.id,
                "external_id": sh.external_id or "",
                "name": sh.name,
                "start_time": sh.start_time_str or "08:00",
                "end_time": sh.end_time_str or "17:00",
                "grace_minutes": sh.grace_minutes,
                "is_active": bool(sh.active),
            })
        resp = self._api_request("POST", "/api/external/v1/shifts/sync", payload={"shifts": payload}, log_category="shifts")
        for r in (resp.get("results") or []):
            oid = r.get("odoo_id")
            ext = str(r.get("external_id") or "").strip()
            if oid and ext:
                rec = self.env["truder.shift"].with_context(active_test=False, truder_skip_cloud_push=True).sudo().browse(int(oid)).exists()
                if rec and rec.external_id != ext:
                    rec.write({"external_id": ext})
        return len(resp.get("results") or [])

    def action_sync_shifts(self):
        self.ensure_one()
        Shift = self.env["truder.shift"].with_context(active_test=False, truder_skip_cloud_push=True).sudo()
        dirty_dom = [("company_id", "in", [self.company_id.id, False])]
        if self.last_sync_at:
            dirty_dom = ["|", ("external_id", "=", False), ("write_date", ">=", fields.Datetime.to_string(self.last_sync_at - timedelta(minutes=10)))] + dirty_dom
        dirty_shs = Shift.search(dirty_dom)
        if dirty_shs:
            self._push_odoo_shifts_to_cloud(dirty_shs)

        pulled = 0
        resp = self._api_request("GET", "/api/external/v1/shifts", log_category="shifts", silent_404=True)
        rows = self._extract_rows(resp, ["shifts", "schedules", "items", "rows"])
        for row in rows:
            ext_id = str(row.get("id") or row.get("shift_id") or row.get("code") or "").strip()
            if not ext_id:
                continue
            vals = {
                "config_id": self.id,
                "company_id": self.company_id.id,
                "external_id": ext_id,
                "name": row.get("name") or row.get("shift_name") or f"Shift {ext_id}",
                "start_time_str": str(row.get("start_time") or row.get("check_in") or "08:00"),
                "end_time_str": str(row.get("end_time") or row.get("check_out") or "17:00"),
                "grace_minutes": int(float(row.get("grace_minutes") or row.get("late_grace") or 15)),
                "is_flexible": bool(row.get("is_flexible", False)),
                "active": bool(row.get("is_active", row.get("active", True))),
            }
            existing = Shift.search([("external_id", "=", ext_id), ("company_id", "in", [self.company_id.id, False])], limit=1)
            if existing:
                existing.with_context(truder_skip_cloud_push=True).write(vals)
            else:
                Shift.with_context(truder_skip_cloud_push=True).create(vals)
            pulled += 1
        return pulled

    def _push_odoo_leaves_to_cloud(self, leaves):
        self.ensure_one()
        if not leaves:
            return 0
        payload = []
        for lv in leaves:
            payload.append({
                "odoo_id": lv.id,
                "external_id": lv.external_id or "",
                "employee_id": lv.employee_id.truder_employee_id or "",
                "employee_name": lv.employee_id.name or "",
                "leave_type": lv.leave_type or "إجازة سنوية اعتيادية",
                "start_date": str(lv.start_date) if lv.start_date else "",
                "end_date": str(lv.end_date or lv.start_date) if (lv.end_date or lv.start_date) else "",
                "total_days": lv.total_days or 1,
                "salary_impact": lv.salary_impact or "paid",
                "reason": lv.reason or "",
                "rejection_reason": lv.rejection_reason or "",
                "approved_by": lv.approved_by_name or self.env.user.name,
                "status": lv.state or "pending",
            })
        resp = self._api_request("POST", "/api/external/v1/leaves/sync", payload={"leaves": payload}, log_category="leaves")
        for r in (resp.get("results") or []):
            oid = r.get("odoo_id")
            ext = str(r.get("external_id") or "").strip()
            if oid and ext:
                rec = self.env["truder.leave"].with_context(truder_skip_cloud_push=True).sudo().browse(int(oid)).exists()
                if rec and rec.external_id != ext:
                    rec.write({"external_id": ext})
        return len(resp.get("results") or [])

    def _push_odoo_excuses_to_cloud(self, excuses):
        self.ensure_one()
        if not excuses:
            return 0
        payload = []
        for ex in excuses:
            payload.append({
                "odoo_id": ex.id,
                "external_id": ex.external_id or "",
                "employee_id": ex.employee_id.truder_employee_id or "",
                "employee_name": ex.employee_id.name or "",
                "category": ex.category or "hourly_permission",
                "excuse_type": ex.excuse_type or "استئذان ساعي",
                "date": str(ex.request_date) if ex.request_date else "",
                "requested_time": ex.requested_time or "",
                "duration_hours": ex.duration_hours or 1.0,
                "reason": ex.reason or "",
                "rejection_reason": ex.rejection_reason or "",
                "status": ex.state or "pending",
            })
        resp = self._api_request("POST", "/api/external/v1/excuses/sync", payload={"excuses": payload}, log_category="excuses")
        for r in (resp.get("results") or []):
            oid = r.get("odoo_id")
            ext = str(r.get("external_id") or "").strip()
            if oid and ext:
                rec = self.env["truder.excuse"].with_context(truder_skip_cloud_push=True).sudo().browse(int(oid)).exists()
                if rec and rec.external_id != ext:
                    rec.write({"external_id": ext})
        return len(resp.get("results") or [])

    def _push_odoo_employees_to_cloud(self, employees=None):
        self.ensure_one()
        Emp = self.env["hr.employee"].with_context(active_test=False, truder_skip_cloud_push=True).sudo()
        records = employees if employees is not None else Emp.search([
            ("company_id", "in", [self.company_id.id, False]),
            ("truder_employee_id", "!=", False),
        ])
        if not records:
            return 0

        # إذا كان لأي موظف مدير في أودو غير مزامن بعد (مثل أحمد باغقار)، نرفعه ضمن الدفعة أولاً ليأخذ ID في التطبيق
        if "parent_id" in Emp._fields:
            unlinked_mgrs = records.mapped("parent_id").filtered(lambda m: m and not m.truder_employee_id)
            if unlinked_mgrs:
                records = unlinked_mgrs | records

        payload_list = []
        for emp in records:
            has_parent_field = "parent_id" in Emp._fields
            parent_rec = emp.parent_id if has_parent_field else False
            sup_ext = parent_rec.truder_employee_id if (parent_rec and parent_rec.truder_employee_id) else ""
            sup_name = parent_rec.name if parent_rec else ""
            sup_email = parent_rec.work_email if (parent_rec and "work_email" in Emp._fields and parent_rec.work_email) else ""
            clear_sup = bool(has_parent_field and not parent_rec)

            br_ext = emp.truder_branch_id.external_id if emp.truder_branch_id and emp.truder_branch_id.external_id else ""
            phone_val = ""
            if "mobile_phone" in Emp._fields and emp.mobile_phone:
                phone_val = emp.mobile_phone
            elif "work_phone" in Emp._fields and emp.work_phone:
                phone_val = emp.work_phone
            ident_val = emp.identification_id if ("identification_id" in Emp._fields and emp.identification_id) else ""
            dept_val = emp.department_id.name if ("department_id" in Emp._fields and emp.department_id) else ""

            item = {
                "odoo_id": emp.id,
                "employee_id": emp.truder_employee_id or "",
                "name": emp.name or "",
                "job_title": emp.job_title if ("job_title" in Emp._fields and emp.job_title) else "",
                "department": dept_val,
                "email": emp.work_email if ("work_email" in Emp._fields and emp.work_email) else "",
                "phone": phone_val,
                "identification_id": ident_val,
                "supervisor_id": sup_ext or None,
                "supervisor_name": sup_name or None,
                "supervisor_email": sup_email or None,
                "clear_supervisor": clear_sup,
                "is_active": bool(emp.active),
                "allow_create": True,
            }
            if br_ext and str(br_ext).isdigit():
                item["branch_id"] = int(br_ext)
            sh_ext = emp.truder_shift_id.external_id if (emp.truder_shift_id and emp.truder_shift_id.external_id) else ""
            item["shift_ext_id"] = sh_ext
            payload_list.append(item)

        if not payload_list:
            return 0

        resp = self._api_request(
            "POST",
            "/api/external/v1/employees/sync",
            payload={"employees": payload_list},
            log_category="employees_push",
            silent_404=False,
        )
        results = resp.get("results") if isinstance(resp, dict) else []
        if isinstance(results, list):
            for r in results:
                oid = r.get("odoo_id")
                new_ext = str(r.get("employee_id") or "").strip()
                if oid and new_ext:
                    rec = Emp.browse(int(oid)).exists()
                    if rec and rec.truder_employee_id != new_ext:
                        rec.with_context(truder_skip_cloud_push=True).write({
                            "truder_employee_id": new_ext,
                            "truder_employee_code": rec.truder_employee_code or new_ext,
                        })
        return len(results) if isinstance(results, list) else 0

    def action_push_employees_to_cloud(self):
        self.ensure_one()
        Emp = self.env["hr.employee"].with_context(active_test=False).sudo()
        all_emps = Emp.search([("company_id", "in", [self.company_id.id, False])])
        pushed = self._push_odoo_employees_to_cloud(all_emps)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("تم رفع التعديلات إلى سحابة Truder"),
                "message": _("تمت مزامنة وتحديث بيانات (%s) موظف من أودو إلى قاعدة بيانات تطبيق Truder بنجاح.") % pushed,
                "type": "success",
                "sticky": False,
            },
        }

    def action_sync_employees(self):
        self.ensure_one()
        Emp = self.env["hr.employee"].with_context(active_test=False, truder_skip_cloud_push=True).sudo()
        Dept = self.env["hr.department"].sudo()
        resp = self._api_request("GET", "/api/external/v1/employees", params={"active_only": "false", "limit": 1000}, log_category="employees")
        rows = self._extract_rows(resp, ["employees", "staff", "items", "rows"])
        matched = 0
        supervisor_links = []

        for row in rows:
            ext_id = str(row.get("employee_id") or row.get("id") or "").strip()
            emp_code = str(row.get("employee_code") or row.get("badge_id") or row.get("code") or "").strip()
            email = str(row.get("email") or "").strip()
            phone = str(row.get("phone") or "").strip()
            job_title = str(row.get("job_title") or "").strip()
            dept_name = str(row.get("department") or "").strip()
            ident_no = str(row.get("national_id") or row.get("iqama_number") or "").strip()
            name = str(row.get("name") or row.get("full_name") or "").strip()
            is_active = bool(row.get("is_active", True)) and str(row.get("status") or "active") != "terminated"
            sup_id = str(row.get("supervisor_id") or row.get("manager_id") or "").strip()

            if not ext_id and not emp_code:
                continue

            domain = [("company_id", "in", [self.company_id.id, False])]
            emp = False
            if ext_id:
                emp = Emp.search(domain + [("truder_employee_id", "=", ext_id)], limit=1)
            if not emp and emp_code:
                for code_field in ("barcode", "pin", "identification_id"):
                    if code_field in Emp._fields:
                        emp = Emp.search(domain + [(code_field, "=", emp_code)], limit=1)
                        if emp:
                            break
            if not emp and email:
                emp = Emp.search(domain + [("work_email", "=ilike", email)], limit=1)
            if not emp and name:
                emp = Emp.search(domain + [("name", "=ilike", name)], limit=1)

            dept_rec = False
            if dept_name:
                dept_rec = Dept.search([("name", "=ilike", dept_name), ("company_id", "in", [self.company_id.id, False])], limit=1)
                if not dept_rec:
                    dept_rec = Dept.create({"name": dept_name, "company_id": self.company_id.id})

            if not emp and name:
                create_vals = {
                    "name": name,
                    "work_email": email or False,
                    "company_id": self.company_id.id,
                    "truder_employee_id": ext_id,
                    "truder_employee_code": emp_code or ext_id,
                    "active": is_active,
                }
                if phone and "mobile_phone" in Emp._fields:
                    create_vals["mobile_phone"] = phone
                if job_title and "job_title" in Emp._fields:
                    create_vals["job_title"] = job_title
                if dept_rec and "department_id" in Emp._fields:
                    create_vals["department_id"] = dept_rec.id
                if ident_no and "identification_id" in Emp._fields:
                    create_vals["identification_id"] = ident_no
                emp = Emp.create(create_vals)

            if emp:
                upd = {
                    "truder_employee_id": ext_id or emp.truder_employee_id,
                    "active": is_active,
                }
                if name and emp.name != name:
                    upd["name"] = name
                if emp_code or ext_id:
                    upd["truder_employee_code"] = emp_code or ext_id
                if email and "work_email" in Emp._fields:
                    upd["work_email"] = email
                if phone and "mobile_phone" in Emp._fields:
                    upd["mobile_phone"] = phone
                if job_title and "job_title" in Emp._fields:
                    upd["job_title"] = job_title
                if dept_rec and "department_id" in Emp._fields:
                    upd["department_id"] = dept_rec.id
                if ident_no and "identification_id" in Emp._fields:
                    upd["identification_id"] = ident_no

                br_ext = str(row.get("branch_id") or "").strip()
                if br_ext:
                    br = self.env["truder.branch"].sudo().search([("external_id", "=", br_ext), ("config_id", "=", self.id)], limit=1)
                    if br:
                        upd["truder_branch_id"] = br.id
                sh_ext = ("cs_" + str(row.get("shift_id")).strip()) if row.get("shift_id") else (f"br_{row.get('branch_id')}_s1" if row.get("branch_id") else "")
                if sh_ext:
                    sh = self.env["truder.shift"].sudo().search([("external_id", "=", sh_ext), ("config_id", "=", self.id)], limit=1)
                    if sh:
                        upd["truder_shift_id"] = sh.id
                emp.with_context(truder_skip_cloud_push=True).write(upd)
                supervisor_links.append((emp, sup_id))
                matched += 1

        # مزامنة كاملة للهيكلة الإدارية (تعيين المدير المباشر أو فك الارتباط إذا أزيل في التطبيق)
        if "parent_id" in Emp._fields:
            for emp_rec, sup_ext_id in supervisor_links:
                if sup_ext_id:
                    mgr = Emp.search([("truder_employee_id", "=", sup_ext_id), ("company_id", "in", [self.company_id.id, False])], limit=1)
                    if mgr and mgr.id != emp_rec.id and emp_rec.parent_id.id != mgr.id:
                        emp_rec.with_context(truder_skip_cloud_push=True).write({"parent_id": mgr.id})
                else:
                    if emp_rec.parent_id:
                        emp_rec.with_context(truder_skip_cloud_push=True).write({"parent_id": False})

        return matched

    def _model_company_domain(self, Model):
        if "company_ids" in Model._fields:
            return ["|", ("company_ids", "in", [self.company_id.id]), ("company_ids", "=", False)]
        if "company_id" in Model._fields:
            return [("company_id", "in", [self.company_id.id, False])]
        return []

    def action_sync_cost_centers(self):
        self.ensure_one()
        payload_list = []
        has_analytic = "account.analytic.account" in self.env
        Analytic = self.env["account.analytic.account"].sudo() if has_analytic else None

        if has_analytic:
            dom = self._model_company_domain(Analytic)
            for aa in Analytic.search(dom, limit=500):
                code_val = (getattr(aa, "code", "") or f"CC-{aa.id}").strip().upper()
                payload_list.append({
                    "odoo_analytic_id": aa.id,
                    "code": code_val,
                    "name": aa.name,
                })

        resp = self._api_request("POST", "/api/external/v1/cost-centers/sync", payload={"cost_centers": payload_list}, log_category="branches", silent_404=True) or {}
        cloud_ccs = resp.get("cost_centers") or []

        created_in_odoo = 0
        if has_analytic and cloud_ccs:
            default_plan_id = False
            if "plan_id" in Analytic._fields and "account.analytic.plan" in self.env:
                Plan = self.env["account.analytic.plan"].sudo()
                plan_rec = Plan.search([], limit=1)
                if not plan_rec:
                    plan_rec = Plan.create({"name": "المشاريع ومراكز التكلفة — Truder"})
                default_plan_id = plan_rec.id

            repush = []
            for cc in cloud_ccs:
                oid = int(cc.get("odoo_analytic_id") or 0)
                c_code = str(cc.get("code") or "").strip().upper()
                c_name = str(cc.get("name") or c_code).strip()
                if not c_code:
                    continue
                aa_rec = Analytic.browse(oid).exists() if oid else Analytic.browse()
                if not aa_rec and "code" in Analytic._fields:
                    aa_rec = Analytic.search([("code", "=", c_code)] + self._model_company_domain(Analytic), limit=1)
                if not aa_rec:
                    aa_rec = Analytic.search([("name", "=", c_name)] + self._model_company_domain(Analytic), limit=1)
                if not aa_rec:
                    create_vals = {"name": c_name}
                    if "code" in Analytic._fields:
                        create_vals["code"] = c_code
                    if "company_id" in Analytic._fields:
                        create_vals["company_id"] = self.company_id.id
                    if default_plan_id and "plan_id" in Analytic._fields:
                        create_vals["plan_id"] = default_plan_id
                    aa_rec = Analytic.create(create_vals)
                    created_in_odoo += 1
                if aa_rec and aa_rec.id != oid:
                    repush.append({"odoo_analytic_id": aa_rec.id, "code": c_code, "name": c_name})
            if repush:
                self._api_request("POST", "/api/external/v1/cost-centers/sync", payload={"cost_centers": repush}, log_category="branches", silent_404=True)

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("تمت مزامنة مراكز التكلفة بنجاح ✅"),
                "message": _("تم ربط (%s) مركز تكلفة سحابي وإنشاء (%s) حساب تحليلي جديد في أودو.") % (len(cloud_ccs), created_in_odoo),
                "type": "success",
                "sticky": False,
            },
        }

    def action_generate_project_cost_move(self):
        self.ensure_one()
        if "account.move" not in self.env:
            raise UserError(_("موديول المحاسبة (Accounting / Invoicing) غير مفعل في قاعدة بيانات أودو الحالية."))

        if self.sync_cost_centers:
            try:
                self.action_sync_cost_centers()
            except Exception:
                pass

        d_from = str(self.cost_period_from or fields.Date.today().replace(day=1))
        d_to = str(self.cost_period_to or fields.Date.today())
        resp = self._api_request("GET", "/api/external/v1/cost-centers", params={"from_date": d_from, "to_date": d_to}, log_category="attendance") or {}
        allocs = resp.get("project_allocations") or []
        if not allocs:
            raise UserError(_("لا توجد جلسات مشاريع مغلقة بتكلفة مالية خلال الفترة (%s إلى %s).") % (d_from, d_to))

        Account = self.env["account.account"].sudo()
        Journal = self.env["account.journal"].sudo()
        Move = self.env["account.move"].sudo()
        MoveLine = self.env["account.move.line"].sudo()

        acc_dom = self._model_company_domain(Account)
        exp_acc = Account.search([("code", "=", (self.cost_expense_account_code or "").strip())] + acc_dom, limit=1) if self.cost_expense_account_code else Account.browse()
        if not exp_acc and "account_type" in Account._fields:
            exp_acc = Account.search([("account_type", "in", ["expense", "expense_direct_cost"])] + acc_dom, limit=1)
        if not exp_acc:
            exp_acc = Account.search(acc_dom, limit=1)

        pay_acc = Account.search([("code", "=", (self.cost_payable_account_code or "").strip())] + acc_dom, limit=1) if self.cost_payable_account_code else Account.browse()
        if not pay_acc and "account_type" in Account._fields:
            pay_acc = Account.search([("account_type", "in", ["liability_current", "liability_payable"])] + acc_dom, limit=1)
        if not pay_acc:
            pay_acc = Account.search([("id", "!=", exp_acc.id)] + acc_dom, limit=1)

        if not exp_acc or not pay_acc:
            raise UserError(_("يرجى إدخال كود حساب مصروف الرواتب وكود حساب الاستحقاق في إعدادات الموصل."))

        j_dom = [("type", "=", "general")] + self._model_company_domain(Journal)
        journal = Journal.search(j_dom, limit=1) or Journal.search(self._model_company_domain(Journal), limit=1)
        if not journal:
            raise UserError(_("لم يتم العثور على دفتر يومية عام (Miscellaneous Journal) في أودو."))

        use_dist = "analytic_distribution" in MoveLine._fields
        use_legacy_aa = (not use_dist) and ("analytic_account_id" in MoveLine._fields)

        line_cmds = []
        total_debit = 0.0
        for al in allocs:
            amt = round(float(al.get("total_cost") or 0.0), 2)
            if amt <= 0:
                continue
            total_debit = round(total_debit + amt, 2)
            cc_code = al.get("cost_center_code") or "CC"
            cc_name = al.get("cost_center_name") or cc_code
            hrs = al.get("total_hours") or 0
            oid = int(al.get("odoo_analytic_id") or 0)

            lv = {
                "name": f"تكلفة عمالة مشروع: {cc_name} ({cc_code}) — {hrs} ساعة",
                "account_id": exp_acc.id,
                "debit": amt,
                "credit": 0.0,
            }
            if oid > 0:
                if use_dist:
                    lv["analytic_distribution"] = {str(oid): 100.0}
                elif use_legacy_aa:
                    lv["analytic_account_id"] = oid
            line_cmds.append((0, 0, lv))

        if total_debit <= 0:
            raise UserError(_("إجمالي التكلفة المحتسبة يساوي صفر."))

        line_cmds.append((0, 0, {
            "name": f"استحقاق تكاليف عمالة المشاريع ({d_from} إلى {d_to}) — Truder SaaS",
            "account_id": pay_acc.id,
            "debit": 0.0,
            "credit": total_debit,
        }))

        move_vals = {
            "move_type": "entry",
            "date": d_to,
            "journal_id": journal.id,
            "ref": f"Truder Project Costs ({d_from} -> {d_to})",
            "line_ids": line_cmds,
        }
        if "company_id" in Move._fields:
            move_vals["company_id"] = self.company_id.id

        move = Move.create(move_vals)
        return {
            "type": "ir.actions.act_window",
            "name": _("📊 قيد توزيع تكاليف المشاريع — Truder SaaS"),
            "res_model": "account.move",
            "res_id": move.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_global_quick_sync(self, *args, **kwargs):
        cfg = self.env["truder.config"].sudo().search([("active", "=", True)], limit=1)
        if not cfg:
            raise UserError(_("يرجى إعداد وتفعيل مفاتيح الربط في (⚙️ إعدادات الربط والمفاتيح) أولاً."))
        return cfg.action_sync_all_now()

    def _resolve_employee(self, row):
        Emp = self.env["hr.employee"].sudo()
        ext_emp_id = str(row.get("employee_id") or row.get("user_id") or "").strip()
        emp_code = str(row.get("employee_code") or row.get("badge_id") or "").strip()
        emp = False
        if ext_emp_id:
            emp = Emp.search([("truder_employee_id", "=", ext_emp_id)], limit=1)
        if not emp and emp_code:
            emp = Emp.search([("truder_employee_code", "=", emp_code)], limit=1)
        if not emp and row.get("employee_name"):
            emp = Emp.search([("name", "=ilike", str(row.get("employee_name")).strip())], limit=1)
        return emp

    def action_sync_attendance(self):
        self.ensure_one()
        Att = self.env["hr.attendance"].sudo()
        date_from = (datetime.utcnow() - timedelta(days=max(60, self.lookback_days or 30))).strftime("%Y-%m-%d")
        date_to = (datetime.utcnow() + timedelta(days=1)).strftime("%Y-%m-%d")

        resp = self._api_request(
            "GET",
            "/api/external/v1/attendance",
            params={"from_date": date_from, "to_date": date_to, "limit": 500},
            log_category="attendance"
        )
        rows = self._extract_rows(resp, ["records", "attendance", "logs", "items", "rows"])
        synced = 0

        for row in rows:
            ev_id = str(row.get("record_id") or row.get("id") or row.get("attendance_id") or "").strip()
            emp = self._resolve_employee(row)
            if not emp:
                continue

            check_in = self._parse_iso_dt(row.get("check_in") or row.get("clock_in") or row.get("in_time"))
            check_out = self._parse_iso_dt(row.get("check_out") or row.get("clock_out") or row.get("out_time"))
            if not check_in:
                continue

            if not ev_id:
                ev_id = f"tr_{emp.id}_{check_in}"

            in_photo_url = str(row.get("check_in_photo_url") or row.get("check_in_photo") or "").strip()
            out_photo_url = str(row.get("check_out_photo_url") or row.get("check_out_photo") or "").strip()
            in_lat = float(row.get("check_in_lat") or 0.0)
            in_lng = float(row.get("check_in_lng") or 0.0)
            out_lat = float(row.get("check_out_lat") or 0.0)
            out_lng = float(row.get("check_out_lng") or 0.0)
            map_url = str(row.get("check_in_map_url") or (f"https://www.google.com/maps?q={in_lat},{in_lng}" if (in_lat and in_lng) else "")).strip()

            vals = {
                "employee_id": emp.id,
                "check_in": check_in,
                "truder_event_id": ev_id,
                "truder_verify_method": str(row.get("verification_type") or row.get("verification_method") or "camera_biometric_gps"),
                "truder_geofence_ok": bool(row.get("inside_geofence", row.get("geofence_verified", True))),
                "truder_late_minutes": int(float(row.get("delay_minutes") or row.get("late_minutes") or 0)),
                "truder_overtime_minutes": int(float(row.get("overtime_minutes") or 0)),
                "truder_branch_name": str(row.get("branch_name") or row.get("location_name") or ""),
                "truder_is_project_session": bool(row.get("is_project_session") or row.get("cost_center_code")),
                "truder_cost_center_code": str(row.get("cost_center_code") or "").strip(),
                "truder_cost_center_name": str(row.get("cost_center_name") or "").strip(),
                "truder_odoo_analytic_id": int(row.get("odoo_analytic_id") or 0),
                "truder_hourly_rate": float(row.get("hourly_rate_snapshot") or 0.0),
                "truder_session_cost": float(row.get("session_cost") or 0.0),
                "truder_transit_delay_minutes": int(float(row.get("transit_delay_minutes") or 0)),
                "truder_auto_switched": bool(row.get("auto_closed_by_switch", False)),
                "truder_check_in_lat": in_lat,
                "truder_check_in_lng": in_lng,
                "truder_check_out_lat": out_lat,
                "truder_check_out_lng": out_lng,
                "truder_map_url": map_url,
                "truder_check_in_photo_url": in_photo_url,
                "truder_check_out_photo_url": out_photo_url,
                "truder_has_photo": bool(in_photo_url or out_photo_url),
            }
            if check_out and check_out >= check_in:
                vals["check_out"] = check_out

            existing = Att.search([("truder_event_id", "=", ev_id)], limit=1)
            try:
                if existing:
                    upd_vals = {
                        "truder_overtime_minutes": vals["truder_overtime_minutes"],
                        "truder_is_project_session": vals["truder_is_project_session"],
                        "truder_cost_center_code": vals["truder_cost_center_code"] or existing.truder_cost_center_code,
                        "truder_cost_center_name": vals["truder_cost_center_name"] or existing.truder_cost_center_name,
                        "truder_odoo_analytic_id": vals["truder_odoo_analytic_id"] or existing.truder_odoo_analytic_id,
                        "truder_hourly_rate": vals["truder_hourly_rate"] or existing.truder_hourly_rate,
                        "truder_session_cost": vals["truder_session_cost"],
                        "truder_transit_delay_minutes": vals["truder_transit_delay_minutes"],
                        "truder_auto_switched": vals["truder_auto_switched"] or existing.truder_auto_switched,
                        "truder_late_minutes": vals["truder_late_minutes"],
                        "truder_map_url": map_url or existing.truder_map_url,
                        "truder_check_in_photo_url": in_photo_url or existing.truder_check_in_photo_url,
                        "truder_check_out_photo_url": out_photo_url or existing.truder_check_out_photo_url,
                        "truder_has_photo": bool(in_photo_url or out_photo_url or existing.truder_check_in_photo),
                    }
                    if check_out and not existing.check_out:
                        upd_vals["check_out"] = check_out
                    if self.sync_attendance_photos:
                        if in_photo_url and (not existing.truder_check_in_photo or b'UklGR' in (existing.truder_check_in_photo[:12] if isinstance(existing.truder_check_in_photo, bytes) else str(existing.truder_check_in_photo)[:12].encode())):
                            b64_in = self._download_image_b64(in_photo_url)
                            if b64_in:
                                upd_vals["truder_check_in_photo"] = b64_in
                        if out_photo_url and (not existing.truder_check_out_photo or b'UklGR' in (existing.truder_check_out_photo[:12] if isinstance(existing.truder_check_out_photo, bytes) else str(existing.truder_check_out_photo)[:12].encode())):
                            b64_out = self._download_image_b64(out_photo_url)
                            if b64_out:
                                upd_vals["truder_check_out_photo"] = b64_out
                    existing.write(upd_vals)
                else:
                    if self.sync_attendance_photos:
                        if in_photo_url:
                            b64_in = self._download_image_b64(in_photo_url)
                            if b64_in:
                                vals["truder_check_in_photo"] = b64_in
                        if out_photo_url:
                            b64_out = self._download_image_b64(out_photo_url)
                            if b64_out:
                                vals["truder_check_out_photo"] = b64_out
                    open_att = Att.search([("employee_id", "=", emp.id), ("check_out", "=", False), ("check_in", "<", check_in)], limit=1)
                    if open_att:
                        open_att.write({"check_out": open_att.check_in})
                    Att.create(vals)
                synced += 1
            except Exception as att_err:
                _logger.warning("Truder attendance row %s skipped: %s", ev_id, att_err)

        return synced

    def action_sync_leaves(self):
        self.ensure_one()
        TrLeave = self.env["truder.leave"].with_context(truder_skip_cloud_push=True).sudo()
        dirty_lvs = TrLeave.search([
            ("company_id", "in", [self.company_id.id, False]),
            "|", ("external_id", "=", False),
            ("write_date", ">=", fields.Datetime.to_string((self.last_sync_at or fields.Datetime.now()) - timedelta(minutes=10)))
        ]) if self.last_sync_at else TrLeave.search([("external_id", "=", False)])
        if dirty_lvs:
            self._push_odoo_leaves_to_cloud(dirty_lvs)
        date_from = (datetime.utcnow() - timedelta(days=max(60, (self.lookback_days or 14) * 3))).strftime("%Y-%m-%d")
        resp = self._api_request(
            "GET",
            "/api/external/v1/leaves",
            params={"from_date": date_from},
            log_category="leaves",
            silent_404=True,
        )
        rows = self._extract_rows(resp, ["leaves", "requests", "items", "rows"])
        pulled = 0
        for row in rows:
            ext_id = str(row.get("id") or row.get("numeric_id") or "").strip()
            if not ext_id:
                continue
            emp = self._resolve_employee(row)
            if not emp:
                continue

            raw_status = str(row.get("status") or "pending").lower()
            mapped_state = "approved" if raw_status in ("approved", "accepted", "validate", "done") else (
                "rejected" if raw_status in ("rejected", "refused", "refuse", "cancelled") else "pending"
            )
            s_date = str(row.get("start_date") or fields.Date.today())[:10]
            e_date = str(row.get("end_date") or s_date)[:10]
            days = max(1, int(float(row.get("total_days") or 1)))
            sal_impact = "unpaid" if str(row.get("salary_impact") or "") == "unpaid" else "paid"

            vals = {
                "config_id": self.id,
                "company_id": self.company_id.id,
                "external_id": ext_id,
                "employee_id": emp.id,
                "leave_type": str(row.get("leave_type") or "إجازة سنوية اعتيادية"),
                "start_date": s_date,
                "end_date": e_date,
                "total_days": days,
                "salary_impact": sal_impact,
                "reason": str(row.get("reason") or ""),
                "rejection_reason": str(row.get("rejection_reason") or ""),
                "approved_by_name": str(row.get("approved_by") or ""),
                "attachment_url": str(row.get("attachment_url") or ""),
                "state": mapped_state,
            }
            existing = TrLeave.search([("external_id", "=", ext_id), ("config_id", "=", self.id)], limit=1)
            if existing:
                existing.with_context(truder_skip_cloud_push=True).write({
                    "leave_type": vals["leave_type"],
                    "salary_impact": sal_impact,
                    "reason": vals["reason"],
                    "state": mapped_state,
                    "total_days": days,
                    "start_date": s_date,
                    "end_date": e_date,
                    "rejection_reason": vals["rejection_reason"],
                    "approved_by_name": vals["approved_by_name"],
                    "attachment_url": vals["attachment_url"],
                })
                lv_rec = existing
            else:
                lv_rec = TrLeave.create(vals)

            if self.auto_create_hr_leave and lv_rec.state == "approved" and not lv_rec.hr_leave_id:
                lv_rec._try_bridge_to_odoo_hr_leave()
            pulled += 1
        return pulled

    def action_sync_excuses(self):
        self.ensure_one()
        Excuse = self.env["truder.excuse"].with_context(truder_skip_cloud_push=True).sudo()
        dirty_exs = Excuse.search([
            ("company_id", "in", [self.company_id.id, False]),
            "|", ("external_id", "=", False),
            ("write_date", ">=", fields.Datetime.to_string((self.last_sync_at or fields.Datetime.now()) - timedelta(minutes=10)))
        ]) if self.last_sync_at else Excuse.search([("external_id", "=", False)])
        if dirty_exs:
            self._push_odoo_excuses_to_cloud(dirty_exs)
        date_from = (datetime.utcnow() - timedelta(days=max(30, self.lookback_days or 14))).strftime("%Y-%m-%d")
        resp = self._api_request(
            "GET",
            "/api/external/v1/excuses",
            params={"from_date": date_from, "exclude_leaves": "1"},
            log_category="excuses",
            silent_404=True,
        )
        rows = self._extract_rows(resp, ["excuses", "requests", "items", "rows"])
        pulled = 0
        for row in rows:
            ext_id = str(row.get("id") or row.get("excuse_id") or "").strip()
            if not ext_id or ext_id.startswith("lev_") or row.get("record_category") == "daily_leave":
                continue
            emp = self._resolve_employee(row)
            if not emp:
                continue

            raw_status = str(row.get("status") or "pending").lower()
            mapped_state = "approved" if raw_status in ("approved", "accepted", "done") else (
                "rejected" if raw_status in ("rejected", "refused", "cancelled") else "pending"
            )
            req_date = str(row.get("date") or row.get("excuse_date") or fields.Date.today())[:10]
            dur_hrs = float(row.get("duration_hours") if row.get("duration_hours") is not None else 0.0)
            cat = "punch_excuse" if (ext_id.startswith("exc_") or row.get("record_category") == "punch_excuse") else "hourly_permission"

            vals = {
                "config_id": self.id,
                "company_id": self.company_id.id,
                "external_id": ext_id,
                "employee_id": emp.id,
                "category": cat,
                "excuse_type": str(row.get("excuse_type") or row.get("type") or "استئذان ساعي"),
                "request_date": req_date,
                "requested_time": str(row.get("requested_time") or ""),
                "duration_hours": dur_hrs,
                "reason": str(row.get("reason") or ""),
                "rejection_reason": str(row.get("rejection_reason") or ""),
                "attachment_url": str(row.get("attachment_url") or ""),
                "state": mapped_state,
            }
            existing = Excuse.search([("external_id", "=", ext_id), ("config_id", "=", self.id)], limit=1)
            if existing:
                existing.with_context(truder_skip_cloud_push=True).write({
                    "excuse_type": vals["excuse_type"],
                    "request_date": req_date,
                    "reason": vals["reason"],
                    "state": mapped_state,
                    "duration_hours": dur_hrs,
                    "requested_time": vals["requested_time"],
                    "rejection_reason": vals["rejection_reason"],
                    "attachment_url": vals["attachment_url"],
                })
            else:
                Excuse.create(vals)
            pulled += 1
        return pulled

    @staticmethod
    def _extract_b64_image(raw_sig):
        s = str(raw_sig or "").strip()
        if not s:
            return False
        if s.startswith("data:image/") and ";base64," in s:
            s = s.split(";base64,", 1)[1].strip()
        if s.startswith("http://") or s.startswith("https://") or len(s) < 32:
            return False
        return s

    def _find_odoo_emp_for_row(self, row):
        Emp = self.env["hr.employee"].with_context(active_test=False).sudo()
        ext_emp = str(row.get("employee_id") or "").strip()
        emp = False
        if ext_emp:
            emp = Emp.search([("truder_employee_id", "=", ext_emp), ("company_id", "in", [self.company_id.id, False])], limit=1)
        if not emp and row.get("employee_name"):
            emp = Emp.search([("name", "=", str(row.get("employee_name")).strip()), ("company_id", "in", [self.company_id.id, False])], limit=1)
        return emp

    def _push_odoo_loans_to_cloud(self, loans):
        self.ensure_one()
        if not loans:
            return 0
        payload = []
        for ln in loans:
            payload.append({
                "odoo_id": ln.id,
                "external_id": ln.external_id or "",
                "employee_id": ln.employee_id.truder_employee_id or "",
                "employee_name": ln.employee_id.name or "",
                "loan_type": ln.loan_type or "loan",
                "amount": ln.amount or 0.0,
                "paid_amount": ln.paid_amount or 0.0,
                "monthly_installment": ln.monthly_installment or 0.0,
                "reason": ln.reason or "",
                "transaction_date": str(ln.transaction_date) if ln.transaction_date else "",
                "status": ln.state or "pending",
            })
        resp = self._api_request("POST", "/api/external/v1/loans/sync", payload={"loans": payload}, log_category="loans")
        for r in (resp.get("results") or []):
            oid = r.get("odoo_id")
            ext = str(r.get("external_id") or "").strip()
            if oid and ext:
                rec = self.env["truder.loan"].with_context(truder_skip_cloud_push=True).sudo().browse(int(oid)).exists()
                if rec and rec.external_id != ext:
                    rec.write({"external_id": ext})
        return len(resp.get("results") or [])

    def action_sync_loans(self):
        self.ensure_one()
        Loan = self.env["truder.loan"].with_context(truder_skip_cloud_push=True).sudo()
        dirty = Loan.search([
            ("company_id", "in", [self.company_id.id, False]),
            "|", ("external_id", "=", False),
            ("write_date", ">=", fields.Datetime.to_string((self.last_sync_at or fields.Datetime.now()) - timedelta(minutes=10)))
        ]) if self.last_sync_at else Loan.search([("external_id", "=", False)])
        if dirty:
            self._push_odoo_loans_to_cloud(dirty)

        pulled = 0
        resp = self._api_request("GET", "/api/external/v1/loans", log_category="loans", silent_404=True)
        for row in self._extract_rows(resp, ["loans", "items", "rows"]):
            ext_id = str(row.get("id") or "").strip()
            emp = self._find_odoo_emp_for_row(row)
            if not ext_id or not emp:
                continue
            st = str(row.get("status") or "pending").lower()
            if st not in ("pending", "pending_signature", "approved", "paid", "rejected"):
                st = "pending"
            ltype = str(row.get("loan_type") or "loan")
            if ltype not in ("loan", "bonus", "repayment"):
                ltype = "loan"
            sig_b64 = self._extract_b64_image(row.get("employee_signature"))
            vals = {
                "config_id": self.id,
                "company_id": self.company_id.id,
                "external_id": ext_id,
                "employee_id": emp.id,
                "loan_type": ltype,
                "amount": float(row.get("amount") or 0.0),
                "paid_amount": float(row.get("paid_amount") or 0.0),
                "monthly_installment": float(row.get("monthly_installment") or 0.0),
                "reason": row.get("reason") or "",
                "transaction_date": str(row.get("transaction_date") or fields.Date.today())[:10],
                "has_signature": bool(row.get("has_signature") or sig_b64),
                "state": st,
            }
            if sig_b64:
                vals["signature_image"] = sig_b64
            ex = Loan.search([("external_id", "=", ext_id), ("company_id", "in", [self.company_id.id, False])], limit=1)
            if ex:
                ex.with_context(truder_skip_cloud_push=True).write(vals)
            else:
                Loan.with_context(truder_skip_cloud_push=True).create(vals)
            pulled += 1
        return pulled

    def _push_odoo_custody_assets_to_cloud(self, recs):
        self.ensure_one()
        if not recs:
            return 0
        payload = []
        for c in recs:
            payload.append({
                "odoo_id": c.id,
                "external_id": c.external_id or "",
                "asset_id": c.truder_asset_id or "",
                "employee_id": c.employee_id.truder_employee_id or "",
                "employee_name": c.employee_id.name or "",
                "asset_name": c.asset_name or "",
                "category": c.category or "أجهزة ومعدات",
                "serial_number": c.serial_number or "",
                "purchase_price": c.purchase_price or 0.0,
                "assigned_date": str(c.assigned_date) if c.assigned_date else "",
                "returned_date": str(c.returned_date) if c.returned_date else "",
                "notes": c.notes or "",
                "status": c.state or "assigned",
            })
        resp = self._api_request("POST", "/api/external/v1/custody/assets/sync", payload={"custody_assets": payload}, log_category="custody_assets")
        for r in (resp.get("results") or []):
            oid = r.get("odoo_id")
            ext = str(r.get("external_id") or "").strip()
            aid = str(r.get("asset_id") or "").strip()
            if oid and ext:
                rec = self.env["truder.custody.asset"].with_context(truder_skip_cloud_push=True).sudo().browse(int(oid)).exists()
                if rec:
                    upd_v = {"external_id": ext}
                    if aid:
                        upd_v["truder_asset_id"] = aid
                    rec.write(upd_v)
        return len(resp.get("results") or [])

    def action_sync_custody_assets(self):
        self.ensure_one()
        AssetCust = self.env["truder.custody.asset"].with_context(truder_skip_cloud_push=True).sudo()
        dirty = AssetCust.search([
            ("company_id", "in", [self.company_id.id, False]),
            "|", ("external_id", "=", False),
            ("write_date", ">=", fields.Datetime.to_string((self.last_sync_at or fields.Datetime.now()) - timedelta(minutes=10)))
        ]) if self.last_sync_at else AssetCust.search([("external_id", "=", False)])
        if dirty:
            self._push_odoo_custody_assets_to_cloud(dirty)

        pulled = 0
        resp = self._api_request("GET", "/api/external/v1/custody/assets", log_category="custody_assets", silent_404=True)
        for row in self._extract_rows(resp, ["custody_assets", "assets", "items", "rows"]):
            ext_id = str(row.get("id") or "").strip()
            emp = self._find_odoo_emp_for_row(row)
            if not ext_id or not emp:
                continue
            st = "returned" if str(row.get("status") or "").lower() == "returned" else "assigned"
            sig_b64 = self._extract_b64_image(row.get("employee_signature"))
            ret_d = str(row.get("returned_date") or "")[:10]
            vals = {
                "config_id": self.id,
                "company_id": self.company_id.id,
                "external_id": ext_id,
                "truder_asset_id": str(row.get("asset_id") or ""),
                "employee_id": emp.id,
                "asset_name": row.get("asset_name") or "عهدة عينية",
                "category": row.get("category") or "أجهزة ومعدات",
                "serial_number": row.get("serial_number") or "",
                "purchase_price": float(row.get("purchase_price") or 0.0),
                "assigned_date": str(row.get("assigned_date") or fields.Date.today())[:10],
                "returned_date": ret_d if len(ret_d) == 10 else False,
                "notes": row.get("notes") or "",
                "has_signature": bool(row.get("has_signature") or sig_b64),
                "state": st,
            }
            if sig_b64:
                vals["signature_image"] = sig_b64
            ex = AssetCust.search([("external_id", "=", ext_id), ("company_id", "in", [self.company_id.id, False])], limit=1)
            if ex:
                ex.with_context(truder_skip_cloud_push=True).write(vals)
            else:
                AssetCust.with_context(truder_skip_cloud_push=True).create(vals)
            pulled += 1
        return pulled

    def _push_odoo_custody_financial_to_cloud(self, recs):
        self.ensure_one()
        if not recs:
            return 0
        payload = []
        for f in recs:
            payload.append({
                "odoo_id": f.id,
                "external_id": f.external_id or "",
                "tx_type": f.tx_type or "allocation",
                "employee_id": f.employee_id.truder_employee_id or "",
                "employee_name": f.employee_id.name or "",
                "amount": f.amount or 0.0,
                "description": f.description or "",
                "rejection_reason": f.rejection_reason or "",
                "approved_by": f.approved_by_name or self.env.user.name,
                "tx_date": str(f.tx_date) if f.tx_date else "",
                "status": f.state or "pending",
            })
        resp = self._api_request("POST", "/api/external/v1/custody/financial/sync", payload={"financial_custody": payload}, log_category="custody_finance")
        for r in (resp.get("results") or []):
            oid = r.get("odoo_id")
            ext = str(r.get("external_id") or "").strip()
            if oid and ext:
                rec = self.env["truder.custody.financial"].with_context(truder_skip_cloud_push=True).sudo().browse(int(oid)).exists()
                if rec and rec.external_id != ext:
                    rec.write({"external_id": ext})
        return len(resp.get("results") or [])

    def action_sync_custody_financial(self):
        self.ensure_one()
        FinCust = self.env["truder.custody.financial"].with_context(truder_skip_cloud_push=True).sudo()
        dirty = FinCust.search([
            ("company_id", "in", [self.company_id.id, False]),
            "|", ("external_id", "=", False),
            ("write_date", ">=", fields.Datetime.to_string((self.last_sync_at or fields.Datetime.now()) - timedelta(minutes=10)))
        ]) if self.last_sync_at else FinCust.search([("external_id", "=", False)])
        if dirty:
            self._push_odoo_custody_financial_to_cloud(dirty)

        pulled = 0
        resp = self._api_request("GET", "/api/external/v1/custody/financial", log_category="custody_finance", silent_404=True)
        for row in self._extract_rows(resp, ["financial_custody", "records", "items", "rows"]):
            ext_id = str(row.get("id") or "").strip()
            emp = self._find_odoo_emp_for_row(row)
            if not ext_id or not emp:
                continue
            st = str(row.get("status") or "pending").lower()
            if st == "accepted":
                st = "approved"
            if st not in ("pending", "approved", "rejected"):
                st = "pending"
            sig_b64 = self._extract_b64_image(row.get("employee_signature"))
            vals = {
                "config_id": self.id,
                "company_id": self.company_id.id,
                "external_id": ext_id,
                "tx_type": "expense" if str(row.get("tx_type")) == "expense" else "allocation",
                "employee_id": emp.id,
                "amount": float(row.get("amount") or 0.0),
                "description": row.get("description") or "",
                "receipt_url": row.get("receipt_url") or "",
                "tx_date": str(row.get("tx_date") or fields.Date.today())[:10],
                "approved_by_name": row.get("approved_by") or "",
                "rejection_reason": row.get("rejection_reason") or "",
                "wallet_allocated": float(row.get("wallet_allocated") or 0.0),
                "wallet_balance": float(row.get("wallet_balance") or 0.0),
                "has_signature": bool(row.get("has_signature") or sig_b64),
                "state": st,
            }
            if sig_b64:
                vals["signature_image"] = sig_b64
            ex = FinCust.search([("external_id", "=", ext_id), ("company_id", "in", [self.company_id.id, False])], limit=1)
            if ex:
                ex.with_context(truder_skip_cloud_push=True).write(vals)
            else:
                FinCust.with_context(truder_skip_cloud_push=True).create(vals)
            pulled += 1
        return pulled

    def _push_odoo_tasks_to_cloud(self, tasks):
        self.ensure_one()
        if not tasks:
            return 0
        payload = []
        for t in tasks:
            sup = t.supervisor_id or t.employee_id.parent_id
            payload.append({
                "odoo_id": t.id,
                "external_id": t.external_id or "",
                "employee_id": t.employee_id.truder_employee_id or "",
                "employee_name": t.employee_id.name or "",
                "supervisor_id": (sup.truder_employee_id if sup else "") or "",
                "supervisor_name": (sup.name if sup else "") or "",
                "title": t.title or "",
                "description": t.description or "",
                "progress": t.progress or 0,
                "is_exit_mission": bool(t.is_exit_mission),
                "allow_delegation": bool(t.allow_delegation),
                "new_reply": t.new_reply_draft or "",
                "status": t.state or "pending",
            })
        resp = self._api_request("POST", "/api/external/v1/tasks/sync", payload={"tasks": payload}, log_category="tasks")
        for r in (resp.get("results") or []):
            oid = r.get("odoo_id")
            ext = str(r.get("external_id") or "").strip()
            if oid and ext:
                rec = self.env["truder.task"].with_context(truder_skip_cloud_push=True).sudo().browse(int(oid)).exists()
                if rec:
                    upd_v = {"external_id": ext}
                    if rec.new_reply_draft:
                        upd_v["new_reply_draft"] = False
                    rec.write(upd_v)
        return len(resp.get("results") or [])

    def action_sync_tasks(self):
        self.ensure_one()
        Task = self.env["truder.task"].with_context(truder_skip_cloud_push=True).sudo()
        dirty = Task.search([
            ("company_id", "in", [self.company_id.id, False]),
            "|", ("external_id", "=", False),
            ("write_date", ">=", fields.Datetime.to_string((self.last_sync_at or fields.Datetime.now()) - timedelta(minutes=10)))
        ]) if self.last_sync_at else Task.search([("external_id", "=", False)])
        if dirty:
            self._push_odoo_tasks_to_cloud(dirty)

        pulled = 0
        Emp = self.env["hr.employee"].with_context(active_test=False).sudo()
        resp = self._api_request("GET", "/api/external/v1/tasks", log_category="tasks", silent_404=True)
        for row in self._extract_rows(resp, ["tasks", "items", "rows"]):
            ext_id = str(row.get("id") or "").strip()
            emp = self._find_odoo_emp_for_row(row)
            if not ext_id or not emp:
                continue
            sup = False
            sup_ext = str(row.get("supervisor_id") or "").strip()
            if sup_ext:
                sup = Emp.search([("truder_employee_id", "=", sup_ext), ("company_id", "in", [self.company_id.id, False])], limit=1)
            if not sup and row.get("supervisor_name"):
                sup = Emp.search([("name", "=", str(row.get("supervisor_name")).strip()), ("company_id", "in", [self.company_id.id, False])], limit=1)
            st = str(row.get("status") or "pending").lower()
            if st not in ("pending", "in_progress", "pending_approval", "completed"):
                st = "pending"
            vals = {
                "config_id": self.id,
                "company_id": self.company_id.id,
                "external_id": ext_id,
                "employee_id": emp.id,
                "supervisor_id": sup.id if sup else (emp.parent_id.id if emp.parent_id else False),
                "title": row.get("title") or "مهمة عمل",
                "description": row.get("description") or "",
                "progress": int(row.get("progress") or 0),
                "is_exit_mission": bool(row.get("is_exit_mission", False)),
                "allow_delegation": bool(row.get("allow_delegation", False)),
                "attachment_url": row.get("attachment_url") or "",
                "task_date": str(row.get("task_date") or fields.Date.today())[:10],
                "replies_count": int(row.get("replies_count") or 0),
                "replies_summary": row.get("replies_summary") or "",
                "state": st,
            }
            ex = Task.search([("external_id", "=", ext_id), ("company_id", "in", [self.company_id.id, False])], limit=1)
            if ex:
                ex.with_context(truder_skip_cloud_push=True).write(vals)
            else:
                Task.with_context(truder_skip_cloud_push=True).create(vals)
            pulled += 1
        return pulled

    def _notify_single_sync_result(self, section_label, count):
        self.ensure_one()
        msg = f"✅ تمت مزامنة {section_label} بنجاح ({count} سجل)"
        self.write({
            "connection_state": "connected",
            "last_sync_at": fields.Datetime.now(),
            "last_status_note": msg,
        })
        ver_str = self.env["ir.module.module"].sudo().search([("name", "=", "base")], limit=1).latest_version or "17.0"
        major_v = int(ver_str.split(".")[0]) if ver_str.split(".")[0].isdigit() else 17
        params = {
            "title": _("مزامنة فردية سريعة — Truder SaaS"),
            "message": msg,
            "type": "success",
            "sticky": False,
        }
        if major_v >= 17:
            params["next"] = {"type": "ir.actions.client", "tag": "soft_reload"}
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": params,
        }

    def action_btn_sync_loans_only(self):
        self.ensure_one()
        cnt = self.action_sync_loans()
        return self._notify_single_sync_result("السلف والقروض المالية", cnt)

    def action_btn_sync_custody_assets_only(self):
        self.ensure_one()
        cnt = self.action_sync_custody_assets()
        return self._notify_single_sync_result("العهد العينية والأصول", cnt)

    def action_btn_sync_custody_financial_only(self):
        self.ensure_one()
        cnt = self.action_sync_custody_financial()
        return self._notify_single_sync_result("العهد المالية وتصفية الفواتير", cnt)

    def action_btn_sync_tasks_only(self):
        self.ensure_one()
        cnt = self.action_sync_tasks()
        return self._notify_single_sync_result("المهام والتكليفات الميدانية", cnt)

    def action_sync_all_now(self):
        self.ensure_one()
        # تنظيف أي سجلات إجازات قديمة كانت مخلوطة في جدول الاستئذانات الساعية
        self.env["truder.excuse"].sudo().search([("external_id", "=like", "lev_%")]).unlink()
        summary = []
        if self.sync_branches:
            summary.append(f"الفروع: {self.action_sync_branches()}")
        if self.sync_shifts:
            summary.append(f"الشفتات: {self.action_sync_shifts()}")
        if self.sync_employees:
            EmpMod = self.env["hr.employee"].with_context(active_test=False).sudo()
            dirty_dom = [("company_id", "in", [self.company_id.id, False])]
            if self.last_sync_at:
                safe_since = self.last_sync_at - timedelta(minutes=10)
                dirty_dom.append(("write_date", ">=", fields.Datetime.to_string(safe_since)))
            else:
                dirty_dom.append(("truder_employee_id", "!=", False))
            dirty_emps = EmpMod.search(dirty_dom)
            pushed_cnt = 0
            if dirty_emps:
                pushed_cnt = self._push_odoo_employees_to_cloud(dirty_emps)
            pulled_cnt = self.action_sync_employees()
            summary.append(f"الموظفون (رفع: {pushed_cnt} | سحب: {pulled_cnt})")
        if self.sync_attendance:
            summary.append(f"البصمات المصورة: {self.action_sync_attendance()}")
        if self.sync_leaves:
            summary.append(f"الإجازات اليومية: {self.action_sync_leaves()}")
        if self.sync_excuses:
            summary.append(f"الاستئذانات والأعذار: {self.action_sync_excuses()}")
        if getattr(self, "sync_loans", True):
            summary.append(f"السلف: {self.action_sync_loans()}")
        if getattr(self, "sync_custody_assets", True):
            summary.append(f"العهد العينية: {self.action_sync_custody_assets()}")
        if getattr(self, "sync_custody_finance", True):
            summary.append(f"العهد المالية: {self.action_sync_custody_financial()}")
        if getattr(self, "sync_tasks", True):
            summary.append(f"المهام: {self.action_sync_tasks()}")

        note = " | ".join(summary) if summary else "لا توجد وحدات مفعلة"
        self.write({
            "connection_state": "connected",
            "last_sync_at": fields.Datetime.now(),
            "last_status_note": f"✅ مزامنة شاملة ناجحة — {note}",
        })
        ver_str = self.env["ir.module.module"].sudo().search([("name", "=", "base")], limit=1).latest_version or "17.0"
        major_v = int(ver_str.split(".")[0]) if ver_str.split(".")[0].isdigit() else 17
        notif_params = {
            "title": _("اكتملت مزامنة Truder SaaS بنجاح"),
            "message": note,
            "type": "success",
            "sticky": False,
        }
        if major_v >= 17:
            notif_params["next"] = {"type": "ir.actions.client", "tag": "soft_reload"}
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": notif_params,
        }

    @api.model
    def cron_run_scheduled_sync(self):
        for cfg in self.search([("active", "=", True)]):
            try:
                cfg.action_sync_all_now()
            except Exception as e:
                _logger.error("Truder SaaS Scheduled Sync failed for %s: %s", cfg.name, e)
                cfg.write({
                    "connection_state": "error",
                    "last_status_note": f"❌ خطأ أثناء المزامنة التلقائية: {e}",
                })
