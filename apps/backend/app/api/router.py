from fastapi import APIRouter

from app.api.routes import (
    admin_catalog,
    admin_orders,
    admin_payments,
    admin_settings,
    admin_users,
    auth,
    bot,
    catalog,
    device,
)

api_router = APIRouter(prefix="/api/v1")
for module in (auth, catalog, bot, device, admin_catalog, admin_orders,
               admin_payments, admin_settings, admin_users):
    api_router.include_router(module.router)