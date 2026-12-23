from fastapi import APIRouter

from app.api.v1.demo import router as demo_router
from app.api.v1.identity import router as identity_router
from app.api.v1.students import router as students_router

api_router = APIRouter()
api_router.include_router(identity_router)
api_router.include_router(students_router)
api_router.include_router(demo_router)
