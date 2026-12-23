# -*- coding: utf-8 -*-
from odoo import fields, models


class TruderSyncLog(models.Model):
    _name = "truder.sync.log"
    _description = "Truder SaaS API Telemetry & Audit Log"
    _order = "create_date desc, id desc"

    config_id = fields.Many2one("truder.config", string="الاتصال", ondelete="cascade")
    category = fields.Selection([
        ("auth", "توثيق المفاتيح"),
        ("branches", "الفروع والنطاقات"),
        ("shifts", "الشفتات"),
        ("employees", "الموظفون"),
        ("attendance", "البصمات المصورة"),
        ("leaves", "الإجازات اليومية"),
        ("excuses", "الاستئذانات والأعذار"),
        ("employees_push", "رفع تعديلات الموظفين"),
        ("loans", "السلف والقروض"),
        ("custody_assets", "العهد العينية"),
        ("custody_finance", "العهد المالية"),
        ("tasks", "المهام والتكليفات"),
        ("system", "النظام"),
    ], string="القسم", default="system")
    endpoint = fields.Char(string="المسار المستدعى")
    status = fields.Selection([("success", "ناجح"), ("error", "خطأ")], string="الحالة")
    http_code = fields.Integer(string="كود HTTP")
    duration_ms = fields.Integer(string="الزمن (ms)")
    message = fields.Text(string="تفاصيل الاستجابة")
