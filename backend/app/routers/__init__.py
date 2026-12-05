"""业务路由汇总：低氧复测工作台专用路由 + 通用资源路由 + 跨模块API路由。

retest 必须排在 resource 之前：/api/retest/workbench 这类两段路径与
通用详情路由 /api/{module}/{entry_id} 同形，先注册的显式路由优先匹配。
"""
from __future__ import annotations

from app.routers import retest
from app.routers import resource
from app.routers import cross_module

ROUTERS = [retest, resource, cross_module]

# Export resource router for backward compatibility
router = resource.router
