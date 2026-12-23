# -*- coding: utf-8 -*-
from odoo import api, fields, models


class TruderShift(models.Model):
    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    _name = "truder.shift"
    _description = "Truder SaaS Work Shift Schedule"
    _order = "name asc"

    name = fields.Char(string="اسم الشفت / المناوبة", required=True)
    external_id = fields.Char(string="معرف الشفت في Truder", index=True, readonly=True)
    config_id = fields.Many2one("truder.config", string="اتصال Truder", ondelete="cascade")
    company_id = fields.Many2one("res.company", string="الشركة", default=lambda self: self.env.company)

    start_time_str = fields.Char(string="وقت بداية الدوام (HH:MM)", default="08:00", required=True)
    end_time_str = fields.Char(string="وقت نهاية الدوام (HH:MM)", default="17:00", required=True)
    grace_minutes = fields.Integer(string="فترة السماح للتأخير (دقيقة)", default=15)
    is_flexible = fields.Boolean(string="دوام مرن؟", default=False)
    resource_calendar_id = fields.Many2one("resource.calendar", string="جدول ساعات العمل المرتبط في أودو")
    active = fields.Boolean(default=True)

    @api.model_create_multi
    def create(self, vals_list):
        cfg_def = self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
        for v in vals_list:
            if cfg_def and not v.get("config_id"):
                v["config_id"] = cfg_def.id
        recs = super(TruderShift, self).create(vals_list)
        if not self.env.context.get("truder_skip_cloud_push") and cfg_def and cfg_def.sync_shifts:
            try:
                cfg_def._push_odoo_shifts_to_cloud(recs)
            except Exception:
                pass
        return recs

    def write(self, vals):
        res = super(TruderShift, self).write(vals)
        watched = {"name", "start_time_str", "end_time_str", "grace_minutes", "is_flexible", "active"}
        if not self.env.context.get("truder_skip_cloud_push") and (watched & set(vals.keys())):
            cfg = self[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and cfg.sync_shifts:
                try:
                    cfg._push_odoo_shifts_to_cloud(self)
                except Exception:
                    pass
        return res

    def action_link_or_create_odoo_calendar(self):
        Cal = self.env["resource.calendar"].sudo()
        for rec in self:
            if not rec.resource_calendar_id:
                cal = Cal.create({
                    "name": f"[Truder] {rec.name} ({rec.start_time_str}-{rec.end_time_str})",
                    "company_id": rec.company_id.id,
                })
                rec.resource_calendar_id = cal.id
