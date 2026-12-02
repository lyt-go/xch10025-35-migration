"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import resource, cross_module, sample_site

# 固定路径路由先注册，通用 /api/{module} 资源路由最后兜底。
ROUTERS = [cross_module, sample_site, resource]
