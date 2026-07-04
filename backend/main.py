from fastapi import FastAPI, Depends, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from datetime import datetime
import os
import qrcode
from io import BytesIO

from database import Base, engine, get_db
from models import Product, Batch, ProductionStage, QualityCheck, Ingredient, Supplier
from schemas import ProductCreate, BatchCreate, StageCreate, QualityCheckCreate, IngredientCreate, SupplierCreate, BatchUpdate, StageUpdate, ProductUpdate
from azure_blob import upload_file_to_blob

from fastapi.responses import StreamingResponse
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib import colors


Base.metadata.create_all(bind=engine)

app = FastAPI(title="ZIIS-TrustFlow Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_BASE_URL = os.getenv("FRONTEND_BASE_URL", "http://localhost:5173")


@app.get("/")
def home():
    return {"message": "ZIIS-TrustFlow backend is running"}


@app.post("/products")
def create_product(product: ProductCreate, db: Session = Depends(get_db)):
    new_product = Product(
        product_name=product.product_name,
        category=product.category,
        description=product.description
    )

    db.add(new_product)
    db.commit()
    db.refresh(new_product)

    return new_product


@app.get("/products")
def get_products(db: Session = Depends(get_db)):
    return db.query(Product).all()


@app.put("/products/{product_id}")
def update_product(product_id: int, product: ProductUpdate, db: Session = Depends(get_db)):
    existing_product = db.query(Product).filter(Product.product_id == product_id).first()

    if not existing_product:
        raise HTTPException(status_code=404, detail="Product not found")

    update_data = product.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(existing_product, field, value)

    db.commit()
    db.refresh(existing_product)

    return existing_product


@app.delete("/products/{product_id}")
def delete_product(product_id: int, db: Session = Depends(get_db)):
    existing_product = db.query(Product).filter(Product.product_id == product_id).first()

    if not existing_product:
        raise HTTPException(status_code=404, detail="Product not found")

    linked_batch = db.query(Batch).filter(Batch.product_id == product_id).first()
    if linked_batch:
        raise HTTPException(
            status_code=400,
            detail="Cannot delete product with existing batches. Delete its batches first."
        )

    db.delete(existing_product)
    db.commit()

    return {"message": "Product deleted successfully"}


@app.post("/batches")
def create_batch(batch: BatchCreate, db: Session = Depends(get_db)):
    existing_batch = db.query(Batch).filter(
        Batch.batch_id == batch.batch_id
    ).first()

    if existing_batch:
        raise HTTPException(status_code=400, detail="Batch already exists")

    qr_url = f"{FRONTEND_BASE_URL}/index.html?batch={batch.batch_id}"

    new_batch = Batch(
        batch_id=batch.batch_id,
        product_id=batch.product_id,
        manufacturing_date=batch.manufacturing_date,
        expiry_date=batch.expiry_date,
        qr_url=qr_url
    )

    db.add(new_batch)
    db.commit()
    db.refresh(new_batch)

    return new_batch


@app.get("/batches")
def get_batches(db: Session = Depends(get_db)):
    return db.query(Batch).all()


@app.put("/batches/{batch_id}")
def update_batch(batch_id: str, batch: BatchUpdate, db: Session = Depends(get_db)):
    existing_batch = db.query(Batch).filter(Batch.batch_id == batch_id).first()

    if not existing_batch:
        raise HTTPException(status_code=404, detail="Batch not found")

    update_data = batch.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(existing_batch, field, value)

    db.commit()
    db.refresh(existing_batch)

    return existing_batch


@app.delete("/batches/{batch_id}")
def delete_batch(batch_id: str, db: Session = Depends(get_db)):
    existing_batch = db.query(Batch).filter(Batch.batch_id == batch_id).first()

    if not existing_batch:
        raise HTTPException(status_code=404, detail="Batch not found")

    db.query(ProductionStage).filter(ProductionStage.batch_id == batch_id).delete()
    db.query(QualityCheck).filter(QualityCheck.batch_id == batch_id).delete()
    db.query(Ingredient).filter(Ingredient.batch_id == batch_id).delete()
    db.delete(existing_batch)
    db.commit()

    return {"message": "Batch and related records deleted successfully"}


@app.post("/stages")
def create_stage(stage: StageCreate, db: Session = Depends(get_db)):
    batch = db.query(Batch).filter(
        Batch.batch_id == stage.batch_id
    ).first()

    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")

    new_stage = ProductionStage(
        batch_id=stage.batch_id,
        stage_name=stage.stage_name,
        stage_order=stage.stage_order,
        description=stage.description,
        timestamp=stage.timestamp
    )

    db.add(new_stage)
    db.commit()
    db.refresh(new_stage)

    return new_stage


@app.get("/stages/{batch_id}")
def get_stages_for_batch(batch_id: str, db: Session = Depends(get_db)):
    return db.query(ProductionStage).filter(
        ProductionStage.batch_id == batch_id
    ).order_by(ProductionStage.stage_order).all()


@app.put("/stages/{stage_id}")
def update_stage(stage_id: int, stage: StageUpdate, db: Session = Depends(get_db)):
    existing_stage = db.query(ProductionStage).filter(
        ProductionStage.stage_id == stage_id
    ).first()

    if not existing_stage:
        raise HTTPException(status_code=404, detail="Stage not found")

    update_data = stage.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(existing_stage, field, value)

    db.commit()
    db.refresh(existing_stage)

    return existing_stage


@app.delete("/stages/{stage_id}")
def delete_stage(stage_id: int, db: Session = Depends(get_db)):
    existing_stage = db.query(ProductionStage).filter(
        ProductionStage.stage_id == stage_id
    ).first()

    if not existing_stage:
        raise HTTPException(status_code=404, detail="Stage not found")

    db.delete(existing_stage)
    db.commit()

    return {"message": "Stage deleted successfully"}


@app.post("/stages/{stage_id}/upload")
def upload_stage_media(
    stage_id: int,
    file: UploadFile = File(...),
    media_type: str = Form(...),
    db: Session = Depends(get_db)
):
    stage = db.query(ProductionStage).filter(
        ProductionStage.stage_id == stage_id
    ).first()

    if not stage:
        raise HTTPException(status_code=404, detail="Stage not found")

    file_url = upload_file_to_blob(file, folder_name=stage.batch_id)

    if media_type == "video":
        stage.video_url = file_url
    elif media_type == "image":
        stage.image_url = file_url
    else:
        raise HTTPException(status_code=400, detail="media_type must be video or image")

    db.commit()
    db.refresh(stage)

    return {
        "message": "File uploaded successfully",
        "file_url": file_url
    }


@app.post("/quality-checks")
def create_quality_check(qc: QualityCheckCreate, db: Session = Depends(get_db)):
    new_qc = QualityCheck(
        batch_id=qc.batch_id,
        checked_by=qc.checked_by,
        result=qc.result,
        remarks=qc.remarks,
        checked_at=qc.checked_at or datetime.utcnow()
    )

    db.add(new_qc)
    db.commit()
    db.refresh(new_qc)

    return new_qc


@app.get("/product/{batch_id}")
def get_product_journey(batch_id: str, db: Session = Depends(get_db)):
    batch = db.query(Batch).filter(
        Batch.batch_id == batch_id
    ).first()

    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")

    product = db.query(Product).filter(
        Product.product_id == batch.product_id
    ).first()

    stages = db.query(ProductionStage).filter(
        ProductionStage.batch_id == batch_id
    ).order_by(ProductionStage.stage_order).all()

    quality_checks = db.query(QualityCheck).filter(
        QualityCheck.batch_id == batch_id
    ).all()

    ingredients = db.query(Ingredient).filter(
    Ingredient.batch_id == batch_id
    ).all()

    ingredient_data = []

    for ing in ingredients:
        supplier = None

        if ing.supplier_id:
            supplier = db.query(Supplier).filter(
                Supplier.supplier_id == ing.supplier_id
            ).first()

        ingredient_data.append({
            "ingredient_id": ing.ingredient_id,
            "ingredient_name": ing.ingredient_name,
            "source": ing.source,
            "quantity": ing.quantity,
            "certification": ing.certification,
            "description": ing.description,
            "supplier_id": ing.supplier_id,
            "supplier": {
                "supplier_id": supplier.supplier_id,
                "supplier_name": supplier.supplier_name,
                "location": supplier.location,
                "certification": supplier.certification,
                "contact_email": supplier.contact_email,
                "contact_phone": supplier.contact_phone,
                "image_url": supplier.image_url
            } if supplier else None
    })

    return {
        "product": product,
        "batch": batch,
        "stages": stages,
        "quality_checks": quality_checks,
        "ingredients": ingredient_data
    }


@app.get("/batches/{batch_id}/qr")
def generate_qr(batch_id: str, db: Session = Depends(get_db)):
    batch = db.query(Batch).filter(
        Batch.batch_id == batch_id
    ).first()

    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")

    qr_image = qrcode.make(batch.qr_url)
    buffer = BytesIO()
    qr_image.save(buffer, format="PNG")
    buffer.seek(0)

    class QRFile:
        filename = f"{batch_id}_qr.png"
        content_type = "image/png"
        file = buffer

    qr_url = upload_file_to_blob(QRFile(), folder_name="qr-codes")

    return {
        "batch_id": batch_id,
        "qr_target_url": batch.qr_url,
        "qr_image_url": qr_url
    }

@app.post("/ingredients")
def create_ingredient(
    ingredient: IngredientCreate,
    db: Session = Depends(get_db)
):
    batch = db.query(Batch).filter(
        Batch.batch_id == ingredient.batch_id
    ).first()

    if not batch:
        raise HTTPException(
            status_code=404,
            detail="Batch not found"
        )

    new_ingredient = Ingredient(
        batch_id=ingredient.batch_id,
        ingredient_name=ingredient.ingredient_name,
        source=ingredient.source,
        quantity=ingredient.quantity,
        certification=ingredient.certification,
        description=ingredient.description,
        supplier_id=ingredient.supplier_id
    )

    db.add(new_ingredient)
    db.commit()
    db.refresh(new_ingredient)

    return new_ingredient


@app.get("/ingredients/{batch_id}")
def get_ingredients(
    batch_id: str,
    db: Session = Depends(get_db)
):
    ingredients = db.query(Ingredient).filter(
        Ingredient.batch_id == batch_id
    ).all()

    return ingredients

@app.post("/suppliers")
def create_supplier(
    supplier: SupplierCreate,
    db: Session = Depends(get_db)
):
    new_supplier = Supplier(
        supplier_name=supplier.supplier_name,
        location=supplier.location,
        certification=supplier.certification,
        contact_email=supplier.contact_email,
        contact_phone=supplier.contact_phone,
        image_url=supplier.image_url
    )

    db.add(new_supplier)
    db.commit()
    db.refresh(new_supplier)

    return new_supplier


@app.get("/suppliers")
def get_suppliers(db: Session = Depends(get_db)):
    return db.query(Supplier).all()


@app.get("/suppliers/{supplier_id}")
def get_supplier(
    supplier_id: int,
    db: Session = Depends(get_db)
):
    supplier = db.query(Supplier).filter(
        Supplier.supplier_id == supplier_id
    ).first()

    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found")

    return supplier


@app.get("/report/{batch_id}")
def download_report(batch_id: str, db: Session = Depends(get_db)):
    batch = db.query(Batch).filter(Batch.batch_id == batch_id).first()

    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")

    product = db.query(Product).filter(Product.product_id == batch.product_id).first()

    stages = db.query(ProductionStage).filter(
        ProductionStage.batch_id == batch_id
    ).order_by(ProductionStage.stage_order).all()

    quality_checks = db.query(QualityCheck).filter(
        QualityCheck.batch_id == batch_id
    ).all()

    ingredients = db.query(Ingredient).filter(
        Ingredient.batch_id == batch_id
    ).all()

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    def new_page():
        pdf.showPage()
        draw_header_footer()
        return height - 100

    def draw_header_footer():
        pdf.setFillColor(colors.HexColor("#0A0806"))
        pdf.rect(0, height - 60, width, 60, fill=True, stroke=False)

        pdf.setFillColor(colors.HexColor("#D6B756"))
        pdf.setFont("Helvetica-Bold", 18)
        pdf.drawString(40, height - 38, "TRUSTFLOW")

        pdf.setFont("Helvetica", 9)
        pdf.setFillColor(colors.grey)
        pdf.drawString(40, 30, "ZIIS-TrustFlow Platform | Product Transparency Report")
        pdf.drawRightString(width - 40, 30, f"Batch: {batch_id}")

    def section_title(title, y):
        pdf.setFillColor(colors.HexColor("#D6B756"))
        pdf.setFont("Helvetica-Bold", 13)
        pdf.drawString(40, y, title)
        pdf.setStrokeColor(colors.HexColor("#D6B756"))
        pdf.line(40, y - 5, width - 40, y - 5)
        return y - 25

    def text_line(label, value, y):
        pdf.setFillColor(colors.black)
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawString(50, y, f"{label}:")
        pdf.setFont("Helvetica", 10)
        pdf.drawString(170, y, str(value or "--"))
        return y - 16

    draw_header_footer()
    y = height - 100

    pdf.setFillColor(colors.black)
    pdf.setFont("Helvetica-Bold", 20)
    pdf.drawString(40, y, "Product Verification Report")

    y -= 30
    pdf.setFont("Helvetica", 11)
    pdf.drawString(40, y, "This report verifies the product journey, ingredients, supplier details, and quality checks.")

    y -= 40
    y = section_title("1. Product Information", y)

    y = text_line("Product Name", product.product_name, y)
    y = text_line("Category", product.category, y)
    y = text_line("Description", product.description, y)

    y -= 15
    y = section_title("2. Batch Information", y)

    y = text_line("Batch ID", batch.batch_id, y)
    y = text_line("Manufacturing Date", batch.manufacturing_date, y)
    y = text_line("Expiry Date", batch.expiry_date, y)
    y = text_line("Status", batch.status, y)

    y -= 15
    y = section_title("3. Ingredients and Supplier Traceability", y)

    if not ingredients:
        y = text_line("Ingredients", "No ingredients added", y)
    else:
        for ing in ingredients:
            if y < 120:
                y = new_page()

            pdf.setFillColor(colors.HexColor("#111111"))
            pdf.setFont("Helvetica-Bold", 10)
            pdf.drawString(50, y, f"Ingredient: {ing.ingredient_name}")
            y -= 15

            pdf.setFont("Helvetica", 10)
            pdf.drawString(65, y, f"Quantity: {ing.quantity or '--'}")
            y -= 15
            pdf.drawString(65, y, f"Certification: {ing.certification or '--'}")
            y -= 15
            pdf.drawString(65, y, f"Source: {ing.source or '--'}")
            y -= 15

            if ing.supplier_id:
                supplier = db.query(Supplier).filter(
                    Supplier.supplier_id == ing.supplier_id
                ).first()

                if supplier:
                    pdf.drawString(65, y, f"Supplier: {supplier.supplier_name}")
                    y -= 15
                    pdf.drawString(65, y, f"Supplier Location: {supplier.location or '--'}")
                    y -= 15
                    pdf.drawString(65, y, f"Supplier Certification: {supplier.certification or '--'}")
                    y -= 15
            else:
                pdf.drawString(65, y, "Supplier: Not linked")
                y -= 15

            y -= 10

    y -= 10
    if y < 140:
        y = new_page()

    y = section_title("4. Production Journey", y)

    for stage in stages:
        if y < 120:
            y = new_page()

        pdf.setFont("Helvetica-Bold", 10)
        pdf.setFillColor(colors.black)
        pdf.drawString(50, y, f"Stage {stage.stage_order}: {stage.stage_name}")
        y -= 15

        pdf.setFont("Helvetica", 10)
        pdf.drawString(65, y, f"Timestamp: {stage.timestamp or '--'}")
        y -= 15

        description = stage.description or "--"
        pdf.drawString(65, y, f"Description: {description[:90]}")
        y -= 20

    y -= 10
    if y < 140:
        y = new_page()

    y = section_title("5. Quality Verification", y)

    if not quality_checks:
        y = text_line("Quality Check", "No quality check added", y)
    else:
        for qc in quality_checks:
            y = text_line("Result", qc.result, y)
            y = text_line("Checked By", qc.checked_by, y)
            y = text_line("Remarks", qc.remarks, y)
            y = text_line("Checked At", qc.checked_at, y)
            y -= 8

    y -= 20
    if y < 120:
        y = new_page()

    y = section_title("6. Final Verification Summary", y)

    media_count = len([s for s in stages if s.video_url or s.image_url])

    y = text_line("Batch Data", "Available", y)
    y = text_line("Production Stages", f"{len(stages)} stages logged", y)
    y = text_line("Media Evidence", f"{media_count} media file(s)", y)
    y = text_line("Quality Status", quality_checks[0].result if quality_checks else "Pending", y)
    y = text_line("TrustFlow Status", "Verified Batch", y)

    pdf.save()
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename={batch_id}_trustflow_report.pdf"
        }
    )