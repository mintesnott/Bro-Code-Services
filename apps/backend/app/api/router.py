from fastapi import APIRouter

from app.api.routes import (
    admin_catalog,
    admin_dashboard,
    admin_orders,
    admin_reports,
    admin_payments,
    admin_settings,
    admin_users,
    auth,
    bot,
    catalog,
    device,
)

api_router = APIRouter(prefix="/api/v1")
for module in (auth, catalog, bot, device, admin_catalog, admin_orders, admin_reports,
               admin_payments, admin_settings, admin_users, admin_dashboard):
    api_router.include_router(module.router)