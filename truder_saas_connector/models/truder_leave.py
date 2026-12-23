# -*- coding: utf-8 -*-
import logging
from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class TruderLeave(models.Model):
    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    _name = "truder.leave"
    _description = "Truder SaaS Daily Employee Leave (In Days)"
    _order = "start_date desc, id desc"
    _rec_name = "leave_type"

    external_id = fields.Char(string="رقم الطلب في Truder", index=True, readonly=True)
    config_id = fields.Many2one("truder.config", string="اتصال Truder", default=lambda self: self.env["truder.config"].sudo().search([("active", "=", True)], limit=1), required=True, ondelete="cascade")
    company_id = fields.Many2one("res.company", string="الشركة", default=lambda self: self.env.company)
    employee_id = fields.Many2one("hr.employee", string="الموظف", required=True, index=True)

    leave_type = fields.Char(string="نوع الإجازة", required=True, default="إجازة سنوية اعتيادية")
    start_date = fields.Date(string="من تاريخ", required=True)
    end_date = fields.Date(string="إلى تاريخ", required=True)
    total_days = fields.Integer(string="المدة (أيام عمل)", default=1, required=True)

    salary_impact = fields.Selection([
        ("paid", "مدفوعة الأجر"),
        ("unpaid", "بدون راتب (خصم)"),
    ], string="أثر الراتب", default="paid")

    reason = fields.Text(string="سبب طلب الإجازة")
    rejection_reason = fields.Text(string="سبب رفض الإدارة (إن وجد)")
    approved_by_name = fields.Char(string="المعتمد")
    attachment_url = fields.Char(string="رابط المرفق / التقرير الطبي")

    state = fields.Selection([
        ("pending", "قيد المراجعة"),
        ("approved", "معتمدة ومقبولة"),
        ("rejected", "مرفوضة"),
    ], string="حالة الإجازة", default="pending")

    hr_leave_id = fields.Integer(string="معرف تقويم أودو (hr.leave)", readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        recs = super(TruderLeave, self).create(vals_list)
        if not self.env.context.get("truder_skip_cloud_push"):
            cfg = recs[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and cfg.sync_leaves:
                try:
                    cfg._push_odoo_leaves_to_cloud(recs)
                except Exception:
                    pass
        return recs

    def write(self, vals):
        res = super(TruderLeave, self).write(vals)
        watched = {"employee_id", "leave_type", "start_date", "end_date", "total_days", "salary_impact", "reason", "rejection_reason", "state"}
        if not self.env.context.get("truder_skip_cloud_push") and (watched & set(vals.keys())):
            cfg = self[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and cfg.sync_leaves:
                try:
                    cfg._push_odoo_leaves_to_cloud(self)
                except Exception:
                    pass
        return res

    def action_approve_leave_cloud(self):
        for rec in self:
            rec.state = "approved"
            rec.approved_by_name = self.env.user.name
            if rec.config_id and rec.external_id:
                rec.config_id._api_request(
                    "POST",
                    "/api/external/v1/leaves/decision",
                    payload={"leave_id": rec.external_id, "status": "approved", "approved_by": self.env.user.name},
                    log_category="leaves",
                    silent_404=True,
                )
            if rec.config_id.auto_create_hr_leave and not rec.hr_leave_id:
                rec._try_bridge_to_odoo_hr_leave()

    def action_reject_leave_cloud(self):
        for rec in self:
            rec.state = "rejected"
            if not rec.rejection_reason:
                rec.rejection_reason = f"تم الرفض من إدارة الموارد البشرية ({self.env.user.name})"
            if rec.config_id and rec.external_id:
                rec.config_id._api_request(
                    "POST",
                    "/api/external/v1/leaves/decision",
                    payload={
                        "leave_id": rec.external_id,
                        "status": "rejected",
                        "rejection_reason": rec.rejection_reason,
                        "approved_by": self.env.user.name,
                    },
                    log_category="leaves",
                    silent_404=True,
                )

    def _try_bridge_to_odoo_hr_leave(self):
        self.ensure_one()
        if "hr.leave" not in self.env:
            return
        try:
            Leave = self.env["hr.leave"].sudo()
            LeaveType = self.env["hr.leave.type"].sudo()
            lt = LeaveType.search([("requires_allocation", "=", "no")], limit=1) or LeaveType.search([], limit=1)
            if not lt:
                return
            lv = Leave.create({
                "name": f"[Truder Leave #{self.external_id}] {self.leave_type} ({self.total_days} أيام)",
                "employee_id": self.employee_id.id,
                "holiday_status_id": lt.id,
                "request_date_from": self.start_date,
                "request_date_to": self.end_date,
            })
            self.hr_leave_id = lv.id
        except Exception as e:
            _logger.warning("Optional hr.leave calendar bridge skipped: %s", e)
