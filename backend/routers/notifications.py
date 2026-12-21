from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select
from db.database import get_session, Fuel, OilProduct
from models.schemas import (
    UnifiedLowStockItem,
    UnifiedLowStockResponse
)
from typing import List, Literal

router = APIRouter(prefix="/api/notifications", tags=["notifications"])

ProductType = Literal["fuel", "oil", "all"]

@router.get("/low-stock", response_model=UnifiedLowStockResponse)
def get_unified_low_stock(
    product_type: ProductType = Query("all", description="fuel | oil | all"),
    include_warning: bool = Query(False, description="Include warning level (stock <= reorder_point) not just <= threshold"),
    session: Session = Depends(get_session)
):
    items: List[UnifiedLowStockItem] = []

    if product_type in ("fuel", "all"):
        fuels = session.exec(select(Fuel)).all()
        for fuel in fuels:
            is_low = fuel.actual_liters <= fuel.threshold
            if not is_low and include_warning:
                is_low = fuel.actual_liters <= fuel.threshold * 1.5
            if is_low:
                urgency = "critical" if fuel.actual_liters <= fuel.threshold * 0.5 else "warning"
                items.append(UnifiedLowStockItem(
                    product_type="fuel",
                    product_id=fuel.id,
                    product_name=fuel.name,
                    brand=None,
                    variant=None,
                    unit="L",
                    current_stock=float(fuel.actual_liters),
                    threshold=float(fuel.threshold),
                    capacity=float(fuel.tank_capacity),
                    needs_restock=True,
                    urgency=urgency,
                    days_remaining=None,
                    fuel_id=fuel.id,
                    oil_id=None
                ))

    if product_type in ("oil", "all"):
        oils = session.exec(select(OilProduct)).all()
        for oil in oils:
            is_low = oil.stock <= oil.low_stock_threshold
            if not is_low and include_warning:
                is_low = oil.stock <= oil.low_stock_threshold * 1.5
            if is_low:
                urgency = "critical" if oil.stock <= oil.low_stock_threshold * 0.5 else "warning"
                product_name = f"{oil.brand} {oil.name}" + (f" {oil.variant}" if oil.variant else "")
                items.append(UnifiedLowStockItem(
                    product_type="oil",
                    product_id=oil.id,
                    product_name=product_name,
                    brand=oil.brand,
                    variant=oil.variant,
                    unit="pcs",
                    current_stock=float(oil.stock),
                    threshold=float(oil.low_stock_threshold),
                    capacity=None,
                    needs_restock=True,
                    urgency=urgency,
                    days_remaining=None,
                    fuel_id=None,
                    oil_id=oil.id
                ))

    def sort_key(x):
        urgency_order = 0 if x.urgency == "critical" else 1
        ratio = x.current_stock / x.threshold if x.threshold > 0 else 999
        return (urgency_order, ratio)

    items.sort(key=sort_key)

    fuel_count = sum(1 for i in items if i.product_type == "fuel")
    oil_count = sum(1 for i in items if i.product_type == "oil")

    return UnifiedLowStockResponse(
        total_count=len(items),
        fuel_count=fuel_count,
        oil_count=oil_count,
        items=items
    )