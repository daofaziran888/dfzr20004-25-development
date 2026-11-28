"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import handover_routes, resource, pipeline_routes

# handover_routes 的 /api/handover/* 是两段路径，必须先于通用 /{module}/{entry_id} 注册。
ROUTERS = [handover_routes, resource, pipeline_routes]
