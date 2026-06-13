"""Project management routes — aggregated from sub-modules."""
from fastapi import APIRouter

from .crud import router as crud_router
from .env_vars import router as env_vars_router
from .datasets import router as datasets_router
from .plans import router as plans_router
from .nl_plan import router as nl_plan_router
from .test_cases import router as test_cases_router
from .modules_groups import router as modules_groups_router
from .integrations import router as integrations_router
from .execution import router as execution_router
from .discovery import router as discovery_router
from .analytics import router as analytics_router
from .webhooks import router as webhooks_router
from .auth import router as auth_router
from .visual_baselines import router as visual_baselines_router

router = APIRouter()
router.include_router(crud_router)
router.include_router(env_vars_router)
router.include_router(datasets_router)
router.include_router(plans_router)
router.include_router(nl_plan_router)
router.include_router(test_cases_router)
router.include_router(modules_groups_router)
router.include_router(integrations_router)
router.include_router(execution_router)
router.include_router(discovery_router)
router.include_router(analytics_router)
router.include_router(webhooks_router)
router.include_router(auth_router)
router.include_router(visual_baselines_router)
