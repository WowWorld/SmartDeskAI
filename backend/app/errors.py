"""业务异常，统一转成 {code, message}。"""

from __future__ import annotations


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, **extra: object) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra


ORDER_UNAVAILABLE = "无法查询该订单，请核对订单编号，或从您的订单列表中选择。"


def order_unavailable() -> AppError:
    """不存在与不属于本人返回完全相同的结果，避免借此探测他人订单。"""
    return AppError(404, "order_unavailable", ORDER_UNAVAILABLE)
