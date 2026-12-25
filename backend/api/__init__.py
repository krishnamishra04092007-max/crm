"""FastAPI domain routers package."""
from .accounts import router as accounts_router
from .activities import router as activities_router
from .attributes import router as attributes_router
from .auth import router as auth_router
from .contacts import router as contacts_router
from .copilot import router as copilot_router
from .dashboard import router as dashboard_router
from .deals import router as deals_router
from .leads import router as leads_router
from .philco import router as philco_router
from .pipelines import router as pipelines_router
from .products import router as products_router
from .quotes import router as quotes_router
from .rbac import router as rbac_router

ALL_ROUTERS = (
    auth_router,
    rbac_router,
    copilot_router,
    philco_router,
    dashboard_router,
    deals_router,
    pipelines_router,
    leads_router,
    contacts_router,
    accounts_router,
    activities_router,
    products_router,
    quotes_router,
    attributes_router,
)

__all__ = ["ALL_ROUTERS"]
