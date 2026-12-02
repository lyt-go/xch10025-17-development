"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from app.routers import weekly, resource, cross_module

# weekly 必须在 resource 之前注册：/api/weekly/comparisons 这类三段路径
# 不能被 /api/{module}/{entry_id} 抢先匹配。
ROUTERS = [weekly, resource, cross_module]
