# -*- coding: utf-8 -*-
from odoo import api, fields, models


class TruderBranch(models.Model):
    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    _name = "truder.branch"
    _description = "Truder SaaS Geofenced Branch"
    _order = "name asc"

    name = fields.Char(string="اسم الفرع / الموقع", required=True)
    code = fields.Char(string="كود الفرع")
    external_id = fields.Char(string="معرف الفرع في Truder", index=True, readonly=True)
    config_id = fields.Many2one("truder.config", string="اتصال Truder", ondelete="cascade")
    company_id = fields.Many2one("res.company", string="الشركة", default=lambda self: self.env.company)

    latitude = fields.Float(string="خط العرض (Latitude)", digits=(10, 7))
    longitude = fields.Float(string="خط الطول (Longitude)", digits=(10, 7))
    geofence_radius = fields.Integer(string="نصف قطر النطاق الجغرافي (متر)", default=150)
    address = fields.Char(string="العنوان التفصيلي")
    is_project_site = fields.Boolean(string="موقع مشروع ميداني؟", default=False)
    cost_center_code = fields.Char(string="كود مركز التكلفة", index=True)
    cost_center_name = fields.Char(string="اسم مركز التكلفة / المشروع")
    odoo_analytic_id = fields.Integer(string="معرف الحساب التحليلي (Analytic ID)")
    active = fields.Boolean(default=True)
    employee_ids = fields.One2many("hr.employee", "truder_branch_id", string="موظفو الفرع")

    @api.model_create_multi
    def create(self, vals_list):
        cfg_def = self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
        for v in vals_list:
            if cfg_def and not v.get("config_id"):
                v["config_id"] = cfg_def.id
        recs = super(TruderBranch, self).create(vals_list)
        if not self.env.context.get("truder_skip_cloud_push") and cfg_def and cfg_def.sync_branches:
            try:
                cfg_def._push_odoo_branches_to_cloud(recs)
            except Exception:
                pass
        return recs

    def write(self, vals):
        res = super(TruderBranch, self).write(vals)
        watched = {"name", "code", "latitude", "longitude", "geofence_radius", "address", "active", "is_project_site", "cost_center_code", "cost_center_name", "odoo_analytic_id"}
        if not self.env.context.get("truder_skip_cloud_push") and (watched & set(vals.keys())):
            cfg = self[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and cfg.sync_branches:
                try:
                    cfg._push_odoo_branches_to_cloud(self)
                except Exception:
                    pass
        return res

    def action_open_branch_map(self):
        self.ensure_one()
        if not self.latitude or not self.longitude:
            return False
        return {
            "type": "ir.actions.act_url",
            "url": f"https://www.google.com/maps?q={self.latitude},{self.longitude}",
            "target": "new",
        }
