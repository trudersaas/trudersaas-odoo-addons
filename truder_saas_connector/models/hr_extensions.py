# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo import api, fields, models, _


class HrEmployeeTruderExt(models.Model):
    _inherit = "hr.employee"

    truder_employee_id = fields.Char(string="معرف الموظف في Truder", index=True, copy=False)
    truder_employee_code = fields.Char(string="الرقم الوظيفي في Truder", index=True, copy=False)
    truder_branch_id = fields.Many2one("truder.branch", string="فرع البصمة الجغرافي")
    truder_shift_id = fields.Many2one("truder.shift", string="شفت الدوام المعتمد")
    truder_subordinates_count = fields.Integer(string="عدد المرؤوسين", compute="_compute_truder_hierarchy_stats")
    truder_is_team_manager = fields.Boolean(string="مدير فريق؟", compute="_compute_truder_hierarchy_stats")

    truder_loan_ids = fields.One2many("truder.loan", "employee_id", string="سلف وقروض الموظف")
    truder_asset_custody_ids = fields.One2many("truder.custody.asset", "employee_id", string="العهد العينية للموظف")
    truder_fin_custody_ids = fields.One2many("truder.custody.financial", "employee_id", string="العهد المالية للموظف")
    truder_task_ids = fields.One2many("truder.task", "employee_id", string="مهام وتكليفات الموظف")

    truder_loan_count = fields.Integer(string="السلف", compute="_compute_truder_ops_360_counts")
    truder_active_loan_balance = fields.Float(string="متبقي السلف القائمة", compute="_compute_truder_ops_360_counts", digits=(12, 2))
    truder_asset_custody_count = fields.Integer(string="العهد العينية", compute="_compute_truder_ops_360_counts")
    truder_fin_custody_count = fields.Integer(string="العهد المالية", compute="_compute_truder_ops_360_counts")
    truder_fin_wallet_balance = fields.Float(string="رصيد العهدة النقدية", compute="_compute_truder_ops_360_counts", digits=(12, 2))
    truder_task_count = fields.Integer(string="المهام", compute="_compute_truder_ops_360_counts")

    @api.depends("truder_loan_ids", "truder_asset_custody_ids", "truder_fin_custody_ids", "truder_task_ids")
    def _compute_truder_ops_360_counts(self):
        for emp in self:
            emp.truder_loan_count = len(emp.truder_loan_ids)
            emp.truder_active_loan_balance = sum(emp.truder_loan_ids.filtered(lambda l: l.state in ("approved", "pending_signature")).mapped("remaining_amount"))
            emp.truder_asset_custody_count = len(emp.truder_asset_custody_ids.filtered(lambda a: a.state == "assigned"))
            emp.truder_fin_custody_count = len(emp.truder_fin_custody_ids)
            emp.truder_fin_wallet_balance = emp.truder_fin_custody_ids[:1].wallet_balance if emp.truder_fin_custody_ids else 0.0
            emp.truder_task_count = len(emp.truder_task_ids)

    def action_view_truder_loans(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": f"💰 سلف وقروض: {self.name}",
            "res_model": "truder.loan",
            "view_mode": "tree,form" if int((self.env["ir.module.module"].sudo().search([("name", "=", "base")], limit=1).latest_version or "17").split(".")[0]) < 18 else "list,form",
            "domain": [("employee_id", "=", self.id)],
            "context": {"default_employee_id": self.id},
        }

    def action_view_truder_asset_custody(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": f"📦 العهد العينية: {self.name}",
            "res_model": "truder.custody.asset",
            "view_mode": "tree,form" if int((self.env["ir.module.module"].sudo().search([("name", "=", "base")], limit=1).latest_version or "17").split(".")[0]) < 18 else "list,form",
            "domain": [("employee_id", "=", self.id)],
            "context": {"default_employee_id": self.id},
        }

    def action_view_truder_fin_custody(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": f"💳 العهد المالية: {self.name}",
            "res_model": "truder.custody.financial",
            "view_mode": "tree,form" if int((self.env["ir.module.module"].sudo().search([("name", "=", "base")], limit=1).latest_version or "17").split(".")[0]) < 18 else "list,form",
            "domain": [("employee_id", "=", self.id)],
            "context": {"default_employee_id": self.id},
        }

    def action_view_truder_tasks(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": f"✅ مهام وتكليفات: {self.name}",
            "res_model": "truder.task",
            "view_mode": "tree,form" if int((self.env["ir.module.module"].sudo().search([("name", "=", "base")], limit=1).latest_version or "17").split(".")[0]) < 18 else "list,form",
            "domain": [("employee_id", "=", self.id)],
            "context": {"default_employee_id": self.id},
        }


    @api.depends("child_ids")
    def _compute_truder_hierarchy_stats(self):
        for emp in self:
            cnt = len(emp.child_ids) if "child_ids" in emp._fields else 0
            emp.truder_subordinates_count = cnt
            emp.truder_is_team_manager = bool(cnt > 0)

    # فلتر الفترة الزمنية التفاعلي الخاص بملف هذا الموظف (من تاريخ -> إلى تاريخ)
    truder_filter_from = fields.Date(
        string="من تاريخ",
        default=lambda self: date.today().replace(day=1),
    )
    truder_filter_to = fields.Date(
        string="إلى تاريخ",
        default=fields.Date.context_today,
    )

    # الجداول المفلترة تلقائياً لهذا الموظف وحده ضمن الفترة المختارة
    truder_filtered_attendance_ids = fields.Many2many(
        "hr.attendance",
        compute="_compute_truder_employee_360_period",
        string="بصمات الموظف في الفترة",
    )
    truder_filtered_leave_ids = fields.Many2many(
        "truder.leave",
        compute="_compute_truder_employee_360_period",
        string="إجازات الموظف في الفترة",
    )
    truder_filtered_excuse_ids = fields.Many2many(
        "truder.excuse",
        compute="_compute_truder_employee_360_period",
        string="استئذانات الموظف في الفترة",
    )

    # مؤشرات وعدادات الفترة المختارة لهذا الموظف فقط
    truder_attendance_count = fields.Integer(string="بصمات الفترة", compute="_compute_truder_employee_360_period")
    truder_photo_punch_count = fields.Integer(string="بصمات بالكاميرا", compute="_compute_truder_employee_360_period")
    truder_leave_count = fields.Integer(string="إجازات الفترة", compute="_compute_truder_employee_360_period")
    truder_excuse_count = fields.Integer(string="استئذانات الفترة", compute="_compute_truder_employee_360_period")

    truder_period_worked_hours = fields.Float(string="إجمالي ساعات العمل", compute="_compute_truder_employee_360_period", digits=(10, 2))
    truder_period_late_mins = fields.Integer(string="إجمالي دقائق التأخير", compute="_compute_truder_employee_360_period")
    truder_period_overtime_mins = fields.Integer(string="إجمالي دقائق الإضافي", compute="_compute_truder_employee_360_period")
    truder_period_project_cost = fields.Float(string="إجمالي تكلفة مشاريع الفترة", compute="_compute_truder_employee_360_period", digits=(12, 2))
    truder_period_leave_days = fields.Integer(string="إجمالي أيام الإجازات المعتمدة", compute="_compute_truder_employee_360_period")
    truder_period_excuse_hours = fields.Float(string="إجمالي ساعات الاستئذان", compute="_compute_truder_employee_360_period", digits=(10, 2))

    @api.depends("truder_filter_from", "truder_filter_to")
    def _compute_truder_employee_360_period(self):
        Att = self.env["hr.attendance"].sudo()
        Lv = self.env["truder.leave"].sudo()
        Ex = self.env["truder.excuse"].sudo()
        for emp in self:
            att_dom = [("employee_id", "=", emp.id)]
            lv_dom = [("employee_id", "=", emp.id)]
            ex_dom = [("employee_id", "=", emp.id)]

            if emp.truder_filter_from:
                dt_from = f"{emp.truder_filter_from} 00:00:00"
                att_dom.append(("check_in", ">=", dt_from))
                lv_dom.append(("end_date", ">=", emp.truder_filter_from))
                ex_dom.append(("request_date", ">=", emp.truder_filter_from))
            if emp.truder_filter_to:
                dt_to = f"{emp.truder_filter_to} 23:59:59"
                att_dom.append(("check_in", "<=", dt_to))
                lv_dom.append(("start_date", "<=", emp.truder_filter_to))
                ex_dom.append(("request_date", "<=", emp.truder_filter_to))

            atts = Att.search(att_dom, order="check_in desc", limit=200)
            lvs = Lv.search(lv_dom, order="start_date desc", limit=100)
            exs = Ex.search(ex_dom, order="request_date desc", limit=100)

            emp.truder_filtered_attendance_ids = atts
            emp.truder_filtered_leave_ids = lvs
            emp.truder_filtered_excuse_ids = exs

            emp.truder_attendance_count = len(atts)
            emp.truder_photo_punch_count = len(atts.filtered(lambda a: bool(a.truder_check_in_photo or a.truder_check_out_photo)))
            emp.truder_leave_count = len(lvs)
            emp.truder_excuse_count = len(exs)

            emp.truder_period_worked_hours = round(sum(atts.mapped("worked_hours")), 2)
            emp.truder_period_late_mins = sum(atts.mapped("truder_late_minutes"))
            emp.truder_period_overtime_mins = sum(atts.mapped("truder_overtime_minutes"))
            emp.truder_period_project_cost = round(sum(atts.mapped("truder_session_cost")), 2)
            emp.truder_period_leave_days = sum(lvs.filtered(lambda l: l.state == "approved").mapped("total_days"))
            emp.truder_period_excuse_hours = round(sum(exs.filtered(lambda x: x.state == "approved").mapped("duration_hours")), 2)

    def action_truder_set_this_month(self):
        today = date.today()
        self.write({"truder_filter_from": today.replace(day=1), "truder_filter_to": today})
        return True

    def action_truder_set_last_month(self):
        today = date.today()
        first_this = today.replace(day=1)
        last_prev = first_this - timedelta(days=1)
        self.write({"truder_filter_from": last_prev.replace(day=1), "truder_filter_to": last_prev})
        return True

    def action_truder_clear_dates(self):
        self.write({"truder_filter_from": False, "truder_filter_to": False})
        return True

    @api.model_create_multi
    def create(self, vals_list):
        records = super(HrEmployeeTruderExt, self).create(vals_list)
        if not self.env.context.get("truder_skip_cloud_push"):
            try:
                cfg = self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
                if cfg and cfg.sync_employees:
                    cfg._push_odoo_employees_to_cloud(records)
            except Exception as e:
                import logging
                logging.getLogger(__name__).warning("Truder live create sync skipped: %s", e)
        return records

    def write(self, vals):
        prev_children = self.mapped("child_ids") if ("child_ids" in vals and "child_ids" in self._fields) else self.env["hr.employee"]
        res = super(HrEmployeeTruderExt, self).write(vals)
        watched = {"name", "job_title", "work_email", "mobile_phone", "work_phone", "department_id", "parent_id", "child_ids", "identification_id", "truder_branch_id", "truder_shift_id", "active"}
        if not self.env.context.get("truder_skip_cloud_push") and (watched & set(vals.keys())):
            try:
                cfg = self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
                if cfg and cfg.sync_employees:
                    to_push = self | prev_children | (self.mapped("child_ids") if "child_ids" in self._fields else self.env["hr.employee"])
                    cfg._push_odoo_employees_to_cloud(to_push)
            except Exception as e:
                import logging
                logging.getLogger(__name__).warning("Truder live write sync skipped: %s", e)
        return res

    def action_truder_sync_hierarchy_bidirectional(self, *args, **kwargs):
        cfg = self.env["truder.config"].sudo().search([("active", "=", True)], limit=1)
        if not cfg:
            return False
        Emp = self.env["hr.employee"].with_context(active_test=False).sudo()
        all_emps = Emp.search([("company_id", "in", [cfg.company_id.id, False]), ("truder_employee_id", "!=", False)])
        pushed = cfg._push_odoo_employees_to_cloud(all_emps)
        pulled = cfg.action_sync_employees()
        ver_str = self.env["ir.module.module"].sudo().search([("name", "=", "base")], limit=1).latest_version or "17.0"
        major_v = int(ver_str.split(".")[0]) if ver_str.split(".")[0].isdigit() else 17
        params = {
            "title": _("تمت مزامنة الهيكل الوظيفي بالاتجاهين ✅"),
            "message": _("تم رفع هيكل (%s) موظف للتطبيق وسحب وتحديث (%s) موظف في أودو.") % (pushed, pulled),
            "type": "success",
            "sticky": False,
        }
        if major_v >= 17:
            params["next"] = {"type": "ir.actions.client", "tag": "soft_reload"}
        return {"type": "ir.actions.client", "tag": "display_notification", "params": params}

    def action_view_truder_subordinates(self):
        self.ensure_one()
        v_mode = "list,form" if self._get_odoo_major() >= 18 else "tree,form"
        return {
            "type": "ir.actions.act_window",
            "name": _("👥 الفريق التابع للمدير — %s") % self.name,
            "res_model": "hr.employee",
            "view_mode": v_mode,
            "domain": [("parent_id", "=", self.id)],
            "context": {"default_parent_id": self.id},
        }

    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    def action_truder_push_this_employee_to_cloud(self):
        self.ensure_one()
        cfg = self.env["truder.config"].sudo().search([("active", "=", True)], limit=1)
        if not cfg:
            return False
        cfg._push_odoo_employees_to_cloud(self)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("تم تحديث التطبيق السحابي — %s") % self.name,
                "message": _("تم إرسال وحفظ تعديلات هذا الموظف فوراً في قاعدة بيانات تطبيق Truder SaaS."),
                "type": "success",
                "sticky": False,
            },
        }

    def action_truder_sync_this_employee_now(self):
        self.ensure_one()
        cfg = self.env["truder.config"].sudo().search([("active", "=", True)], limit=1)
        if not cfg:
            return False
        cfg.action_sync_employees()
        cfg.action_sync_attendance()
        cfg.action_sync_leaves()
        cfg.action_sync_excuses()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("تم تحديث ملف الموظف — %s") % self.name,
                "message": _("تم سحب أحدث البصمات المصورة والإجازات والاستئذانات من سحابة Truder."),
                "type": "success",
                "sticky": False,
            },
        }

    def _get_odoo_major(self):
        ver = self.env["ir.module.module"].sudo().search([("name", "=", "base")], limit=1).latest_version or "17.0"
        return int(ver.split(".")[0]) if ver.split(".")[0].isdigit() else 17

    def action_view_truder_attendances(self):
        self.ensure_one()
        v_mode = "list,form" if self._get_odoo_major() >= 18 else "tree,form"
        dom = [("employee_id", "=", self.id)]
        if self.truder_filter_from:
            dom.append(("check_in", ">=", f"{self.truder_filter_from} 00:00:00"))
        if self.truder_filter_to:
            dom.append(("check_in", "<=", f"{self.truder_filter_to} 23:59:59"))
        return {
            "type": "ir.actions.act_window",
            "name": _("📸 بصمات الكاميرا — %s") % self.name,
            "res_model": "hr.attendance",
            "view_mode": v_mode,
            "domain": dom,
            "context": {"default_employee_id": self.id, "form_view_ref": "truder_saas_connector.view_truder_attendance_camera_form"},
        }

    def action_view_truder_leaves(self):
        self.ensure_one()
        v_mode = "list,form" if self._get_odoo_major() >= 18 else "tree,form"
        dom = [("employee_id", "=", self.id)]
        if self.truder_filter_from:
            dom.append(("end_date", ">=", self.truder_filter_from))
        if self.truder_filter_to:
            dom.append(("start_date", "<=", self.truder_filter_to))
        return {
            "type": "ir.actions.act_window",
            "name": _("🌴 الإجازات اليومية — %s") % self.name,
            "res_model": "truder.leave",
            "view_mode": v_mode,
            "domain": dom,
            "context": {"default_employee_id": self.id},
        }

    def action_view_truder_excuses(self):
        self.ensure_one()
        v_mode = "list,form" if self._get_odoo_major() >= 18 else "tree,form"
        dom = [("employee_id", "=", self.id)]
        if self.truder_filter_from:
            dom.append(("request_date", ">=", self.truder_filter_from))
        if self.truder_filter_to:
            dom.append(("request_date", "<=", self.truder_filter_to))
        return {
            "type": "ir.actions.act_window",
            "name": _("⏱️ الاستئذانات والأعذار — %s") % self.name,
            "res_model": "truder.excuse",
            "view_mode": v_mode,
            "domain": dom,
            "context": {"default_employee_id": self.id},
        }


class HrAttendanceTruderExt(models.Model):
    _inherit = "hr.attendance"

    truder_event_id = fields.Char(string="رقم الحركة في Truder", index=True, copy=False, readonly=True)
    truder_verify_method = fields.Char(string="طريقة التحقق", readonly=True)
    truder_geofence_ok = fields.Boolean(string="داخل نطاق الفرع (GPS)؟", default=True, readonly=True)
    truder_late_minutes = fields.Integer(string="تأخير (دقيقة)", readonly=True)
    truder_overtime_minutes = fields.Integer(string="إضافي (دقيقة)", readonly=True)
    truder_branch_name = fields.Char(string="الفرع", readonly=True)
    truder_is_project_session = fields.Boolean(string="جلسة مشروع؟", default=False, readonly=True)
    truder_cost_center_code = fields.Char(string="كود مركز التكلفة", index=True, readonly=True)
    truder_cost_center_name = fields.Char(string="المشروع / مركز التكلفة", readonly=True)
    truder_odoo_analytic_id = fields.Integer(string="Analytic ID", readonly=True)
    truder_hourly_rate = fields.Float(string="تكلفة الساعة", digits=(12, 2), readonly=True)
    truder_session_cost = fields.Float(string="تكلفة الجلسة", digits=(12, 2), readonly=True)
    truder_transit_delay_minutes = fields.Integer(string="تأخير انتقال (د)", readonly=True)
    truder_auto_switched = fields.Boolean(string="تبديل تلقائي بين موقعين؟", default=False, readonly=True)

    truder_check_in_lat = fields.Float(string="خط عرض الحضور", digits=(10, 7), readonly=True)
    truder_check_in_lng = fields.Float(string="خط طول الحضور", digits=(10, 7), readonly=True)
    truder_check_out_lat = fields.Float(string="خط عرض الانصراف", digits=(10, 7), readonly=True)
    truder_check_out_lng = fields.Float(string="خط طول الانصراف", digits=(10, 7), readonly=True)
    truder_map_url = fields.Char(string="رابط الموقع الجغرافي", readonly=True)

    truder_has_photo = fields.Boolean(string="موثق بالكاميرا؟", default=False, readonly=True)
    truder_check_in_photo_url = fields.Char(string="رابط صورة الحضور", readonly=True)
    truder_check_out_photo_url = fields.Char(string="رابط صورة الانصراف", readonly=True)
    truder_check_in_photo = fields.Binary(string="📸 كاميرا الحضور", attachment=True, readonly=True)
    truder_check_out_photo = fields.Binary(string="📸 كاميرا الانصراف", attachment=True, readonly=True)

    def action_open_punch_form(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("📸 تفاصيل وصور البصمة — %s") % self.employee_id.name,
            "res_model": "hr.attendance",
            "res_id": self.id,
            "view_mode": "form",
            "views": [(self.env.ref("truder_saas_connector.view_truder_attendance_camera_form").id, "form")],
            "target": "new",
        }

    def action_open_punch_map(self):
        self.ensure_one()
        url = self.truder_map_url
        if not url and self.truder_check_in_lat and self.truder_check_in_lng:
            url = f"https://www.google.com/maps?q={self.truder_check_in_lat},{self.truder_check_in_lng}"
        if not url:
            return False
        return {
            "type": "ir.actions.act_url",
            "url": url,
            "target": "new",
        }
