from fastapi import APIRouter

from app.api.routes import (
    admin_campaigns,
    admin_catalog,
    admin_customers,
    admin_dashboard,
    admin_orders,
    admin_payments,
    admin_reports,
    admin_reward_claims,
    admin_service_transactions,
    admin_services,
    admin_settings,
    admin_users,
    auth,
    bot,
    catalog,
    device,
    miniapp,
)

api_router = APIRouter(prefix="/api/v1")
for module in (auth, catalog, bot, device, miniapp, admin_catalog, admin_customers, admin_orders, admin_reports,
               admin_payments, admin_settings, admin_users, admin_dashboard, admin_campaigns, admin_services, admin_service_transactions, admin_reward_claims):
    api_router.include_router(module.router)