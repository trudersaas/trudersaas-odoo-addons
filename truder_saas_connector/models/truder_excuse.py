# -*- coding: utf-8 -*-
from odoo import api, fields, models


class TruderExcuse(models.Model):
    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    _name = "truder.excuse"
    _description = "Truder SaaS Hourly Permission & Attendance Excuse"
    _order = "request_date desc, id desc"
    _rec_name = "excuse_type"

    external_id = fields.Char(string="رقم الطلب في Truder", index=True)
    config_id = fields.Many2one("truder.config", string="اتصال Truder", required=True, ondelete="cascade")
    company_id = fields.Many2one("res.company", string="الشركة", default=lambda self: self.env.company)
    employee_id = fields.Many2one("hr.employee", string="الموظف", required=True, index=True)

    category = fields.Selection([
        ("hourly_permission", "استئذان ساعي أثناء الدوام"),
        ("punch_excuse", "عذر تأخير / تبرير بصمة"),
    ], string="تصنيف الطلب", default="hourly_permission")

    excuse_type = fields.Char(string="نوع الاستئذان / العذر", default="استئذان ساعي")
    request_date = fields.Date(string="التاريخ", required=True, default=fields.Date.context_today)
    requested_time = fields.Char(string="وقت الاستئذان (HH:MM)")
    duration_hours = fields.Float(string="مدة الاستئذان (بالساعات)", default=1.0)
    reason = fields.Text(string="السبب وتفاصيل الموظف")
    rejection_reason = fields.Text(string="ملاحظة / سبب الرفض")
    attachment_url = fields.Char(string="رابط المرفق / الإثبات")
    attachment_file = fields.Binary(string="مرفق محلي")
    attachment_filename = fields.Char(string="اسم المرفق")

    state = fields.Selection([
        ("pending", "قيد المراجعة"),
        ("approved", "معتمد"),
        ("rejected", "مرفوض"),
    ], string="حالة الاستئذان", default="pending")

    @api.model_create_multi
    def create(self, vals_list):
        recs = super(TruderExcuse, self).create(vals_list)
        if not self.env.context.get("truder_skip_cloud_push"):
            cfg = recs[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and cfg.sync_excuses:
                try:
                    cfg._push_odoo_excuses_to_cloud(recs)
                except Exception:
                    pass
        return recs

    def write(self, vals):
        res = super(TruderExcuse, self).write(vals)
        watched = {"employee_id", "category", "excuse_type", "request_date", "requested_time", "duration_hours", "reason", "rejection_reason", "state"}
        if not self.env.context.get("truder_skip_cloud_push") and (watched & set(vals.keys())):
            cfg = self[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and cfg.sync_excuses:
                try:
                    cfg._push_odoo_excuses_to_cloud(self)
                except Exception:
                    pass
        return res

    def action_push_or_approve_cloud(self):
        for rec in self:
            rec.state = "approved"
            if rec.config_id:
                payload = {
                    "excuse_id": rec.external_id or "",
                    "employee_id": rec.employee_id.truder_employee_id or "",
                    "date": str(rec.request_date),
                    "type": rec.excuse_type,
                    "duration_hours": rec.duration_hours,
                    "reason": rec.reason or "",
                    "status": "approved",
                }
                res = rec.config_id._api_request("POST", "/api/external/v1/excuses/decision", payload=payload, log_category="excuses", silent_404=True)
                ext = (res.get("data") or {}).get("id") or res.get("id")
                if ext and not rec.external_id:
                    rec.external_id = str(ext)

    def action_reject_cloud(self):
        for rec in self:
            rec.state = "rejected"
            if rec.config_id and rec.external_id:
                payload = {
                    "excuse_id": rec.external_id,
                    "status": "rejected",
                    "reason": rec.rejection_reason or "تم الرفض عبر نظام Odoo ERP",
                }
                rec.config_id._api_request("POST", "/api/external/v1/excuses/decision", payload=payload, log_category="excuses", silent_404=True)
