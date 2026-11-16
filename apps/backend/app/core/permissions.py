import enum


class AdminRole(str, enum.Enum):
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    SUPPORT = "support"


class Permission(str, enum.Enum):
    CATALOG_MANAGE = "catalog:manage"
    ORDERS_VIEW = "orders:view"
    ORDERS_MANAGE = "orders:manage"
    PAYMENTS_REVIEW = "payments:review"
    PAYMENTS_OVERRIDE = "payments:override"
    SETTINGS_MANAGE = "settings:manage"
    ADMINS_MANAGE = "admins:manage"
    CAMPAIGNS_MANAGE = "campaigns:manage"
    SERVICES_MANAGE = "services:manage"
    SERVICE_TRANSACTIONS_MANAGE = "service_transactions:manage"


ROLE_PERMISSIONS: dict[AdminRole, set[Permission]] = {
    AdminRole.SUPER_ADMIN: set(Permission),
    AdminRole.ADMIN: {
        Permission.CATALOG_MANAGE, Permission.ORDERS_VIEW,
        Permission.ORDERS_MANAGE, Permission.PAYMENTS_REVIEW,
        Permission.CAMPAIGNS_MANAGE,
        Permission.SERVICE_TRANSACTIONS_MANAGE,
    },
    AdminRole.SUPPORT: {Permission.ORDERS_VIEW, Permission.ORDERS_MANAGE},
}


def has_permission(role: str, permission: Permission) -> bool:
    try:
        return permission in ROLE_PERMISSIONS[AdminRole(role)]
    except ValueError:
        return False  # unknown role string -> no permissions