from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Request
from sqlmodel import Session, select
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel
from db.database import get_session, OilProduct, OilRestockLog
from services.auth import get_current_user, User, require_admin
from dotenv import load_dotenv
from pathlib import Path
import os, uuid, mimetypes

router = APIRouter(prefix="/oils", tags=["Oils"])

UPLOAD_DIR = Path(__file__).resolve().parents[1] / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

class OilCreate(BaseModel):
    brand: str
    name: str
    variant: Optional[str] = None
    stock: int = 0
    price: float
    cost: float = 0
    low_stock_threshold: int = 5
    image_url: Optional[str] = None

class OilRestockRequest(BaseModel):
    quantity_added: int
    unit_cost: float
    supplier: Optional[str] = None

@router.post("/", response_model=OilProduct)
def create_oil(
    data: OilCreate, 
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    oil = OilProduct(**data.model_dump(), updated_at=datetime.now())
    session.add(oil)
    session.flush()

    if data.stock > 0 and data.cost > 0:
        total_initial_cost = round(data.stock * data.cost, 2)
        initial_log = OilRestockLog(
            oil_product_id=oil.id,
            quantity_added=data.stock,
            total_cost=total_initial_cost,
            supplier="Initial Inventory",
            restocked_by=current_user.id,
            restocked_at=datetime.now()
        )
        session.add(initial_log)

    session.commit()
    session.refresh(oil)
    return oil

@router.get("/", response_model=List[OilProduct])
def list_oils(session: Session = Depends(get_session)):
    return session.exec(select(OilProduct).order_by(OilProduct.brand, OilProduct.name)).all()

@router.get("/{oil_id}", response_model=OilProduct)
def get_oil(oil_id: int, session: Session = Depends(get_session)):
    oil = session.get(OilProduct, oil_id)
    if not oil:
        raise HTTPException(404, "Oil product not found")
    return oil

@router.put("/{oil_id}", response_model=OilProduct, dependencies=[Depends(require_admin)])
def update_oil(oil_id: int, data: OilCreate, session: Session = Depends(get_session)):
    oil = session.get(OilProduct, oil_id)
    if not oil:
        raise HTTPException(404, "Not found")
    updates = data.model_dump(exclude_unset=True)
    if updates.get("image_url") is None:
        updates.pop("image_url", None)
    for k, v in updates.items():
        setattr(oil, k, v)
    oil.updated_at = datetime.now()
    session.add(oil)
    session.commit()
    session.refresh(oil)
    return oil

@router.post("/{oil_id}/restock")
def restock_oil(
    oil_id: int, 
    data: OilRestockRequest, 
    session: Session = Depends(get_session), 
    current_user: User = Depends(get_current_user)
):
    oil = session.get(OilProduct, oil_id)
    if not oil:
        raise HTTPException(404, "Oil product not found")
    if data.quantity_added <= 0:
        raise HTTPException(400, "Quantity must be positive")
    if data.unit_cost < 0:
        raise HTTPException(400, "Unit cost cannot be negative")

    total_batch_cost = round(data.quantity_added * data.unit_cost, 2)

    current_total_value = oil.stock * oil.cost
    new_total_value = current_total_value + total_batch_cost
    new_total_stock = oil.stock + data.quantity_added

    if new_total_stock > 0:
        oil.cost = round(new_total_value / new_total_stock, 2)

    oil.stock = new_total_stock
    oil.updated_at = datetime.now()

    log = OilRestockLog(
        oil_product_id=oil.id,
        quantity_added=data.quantity_added,
        total_cost=total_batch_cost,
        supplier=data.supplier,
        restocked_by=current_user.id,
        restocked_at=datetime.now()
    )
    
    session.add(oil)
    session.add(log)
    session.commit()
    session.refresh(oil)

    return {
        "message": f"Restocked {data.quantity_added} pcs of {oil.brand} {oil.name}",
        "new_stock": oil.stock,
        "unit_cost": data.unit_cost,
        "total_cost": total_batch_cost,
        "base_cost_per_unit": oil.cost,
        "selling_price": oil.price,
        "needs_restock": oil.stock <= oil.low_stock_threshold
    }

@router.post("/{oil_id}/upload-image")
async def upload_oil_image(
    oil_id: int, 
    request: Request,
    file: UploadFile = File(...), 
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    oil = session.get(OilProduct, oil_id)
    if not oil:
        raise HTTPException(404, "Oil product not found")

    allowed_types = ["image/jpeg", "image/png", "image/webp"]
    if file.content_type not in allowed_types:
        raise HTTPException(400, "Only JPEG, PNG, and WebP images are allowed")

    ext = file.filename.split(".")[-1] if file.filename and "." in file.filename else "jpg"
    filename = f"oil_{oil_id}_{uuid.uuid4().hex[:8]}.{ext}"
    file_path = UPLOAD_DIR / filename

    file_bytes = await file.read()
    with open(file_path, "wb") as f:
        f.write(file_bytes)

    base_url = str(request.base_url).rstrip("/")
    rel_url = f"/static/uploads/{filename}"
    oil.image_url = rel_url
    oil.updated_at = datetime.now()
    session.add(oil)
    session.commit()
    session.refresh(oil)

    return {
        "message": "Image uploaded locally",
        "oil_id": oil.id,
        "image_url": rel_url
    }