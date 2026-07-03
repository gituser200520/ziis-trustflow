from pydantic import BaseModel
from typing import Optional
from datetime import date, datetime


class ProductCreate(BaseModel):
    product_name: str
    category: Optional[str] = None
    description: Optional[str] = None


class ProductUpdate(BaseModel):
    product_name: Optional[str] = None
    category: Optional[str] = None
    description: Optional[str] = None


class BatchCreate(BaseModel):
    batch_id: str
    product_id: int
    manufacturing_date: Optional[date] = None
    expiry_date: Optional[date] = None


class StageCreate(BaseModel):
    batch_id: str
    stage_name: str
    stage_order: int
    description: Optional[str] = None
    timestamp: Optional[datetime] = None


class BatchUpdate(BaseModel):
    product_id: Optional[int] = None
    manufacturing_date: Optional[date] = None
    expiry_date: Optional[date] = None
    status: Optional[str] = None


class StageUpdate(BaseModel):
    stage_name: Optional[str] = None
    stage_order: Optional[int] = None
    description: Optional[str] = None
    timestamp: Optional[datetime] = None


class QualityCheckCreate(BaseModel):
    batch_id: str
    checked_by: str
    result: str
    remarks: Optional[str] = None
    checked_at: Optional[datetime] = None

class IngredientCreate(BaseModel):
    batch_id: str
    ingredient_name: str
    source: Optional[str] = None
    quantity: Optional[str] = None
    certification: Optional[str] = None
    description: Optional[str] = None
    supplier_id: Optional[int] = None

class SupplierCreate(BaseModel):
    supplier_name: str
    location: Optional[str] = None
    certification: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    image_url: Optional[str] = None