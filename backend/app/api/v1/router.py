from fastapi import APIRouter

# Domain routers are added here in later phases. Keeping the versioned router
# in place prevents product routes from being mounted at an unversioned path.
api_router = APIRouter()
