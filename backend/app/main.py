"""野生动物追踪与研究系统 后端服务入口。

启动：uvicorn app.main:app --host 127.0.0.1 --port 8000
健康检查：GET /api/health
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import ROUTERS
from app.store import store

# 通用资源路由里 /api/{module} 排在固定路径之后注册，避免固定路径被动态路径抢先匹配。
# 新版 FastAPI 会在同一层级按“字面段更具体”优先匹配，所以这里的注册顺序只作兜底。
app = FastAPI(title="野生动物追踪与研究系统", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/health")
def health() -> dict[str, object]:
    """健康检查：确认服务已经监听、示例数据已经就绪。"""
    return {"ok": True, "app": settings.app_name, "modules": len(store.module_names())}


@app.get("/api/overview")
def overview() -> dict[str, object]:
    """运营概览：把各业务模块的待处理量汇总成看板卡片。"""
    return store.overview()


# 通用资源路由放最后注册；样区切换等固定路径即使先注册也能命中。
for module in ROUTERS:
    app.include_router(module.router)
