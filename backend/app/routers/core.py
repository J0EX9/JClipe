"""Phase 1 CRUD endpoints for core entities."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db

router = APIRouter(prefix="/api", tags=["core"])


@router.get("/projects", response_model=list[schemas.ProjectRead])
def list_projects(db: Session = Depends(get_db)):
    return db.query(models.Project).order_by(models.Project.created_at.desc()).all()


@router.post("/projects", response_model=schemas.ProjectRead)
def create_project(payload: schemas.ProjectCreate, db: Session = Depends(get_db)):
    project = models.Project(**payload.model_dump())
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.get("/clips", response_model=list[schemas.ClipRead])
def list_clips(project_id: int | None = None, db: Session = Depends(get_db)):
    query = db.query(models.Clip)
    if project_id is not None:
        query = query.filter(models.Clip.project_id == project_id)
    return query.order_by(models.Clip.virality_score.desc()).all()


@router.get("/style-packs", response_model=list[schemas.StylePackRead])
def list_style_packs(db: Session = Depends(get_db)):
    return db.query(models.StylePack).order_by(models.StylePack.created_at.desc()).all()


@router.post("/style-packs", response_model=schemas.StylePackRead)
def create_style_pack(payload: schemas.StylePackCreate, db: Session = Depends(get_db)):
    pack = models.StylePack(**payload.model_dump())
    db.add(pack)
    db.commit()
    db.refresh(pack)
    return pack


@router.get("/campaigns", response_model=list[schemas.CampaignRead])
def list_campaigns(db: Session = Depends(get_db)):
    return db.query(models.Campaign).order_by(models.Campaign.created_at.desc()).all()


@router.post("/campaigns", response_model=schemas.CampaignRead)
def create_campaign(payload: schemas.CampaignCreate, db: Session = Depends(get_db)):
    campaign = models.Campaign(**payload.model_dump())
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return campaign


@router.get("/payouts", response_model=list[schemas.PayoutRead])
def list_payouts(db: Session = Depends(get_db)):
    return db.query(models.Payout).order_by(models.Payout.created_at.desc()).all()


@router.post("/payouts", response_model=schemas.PayoutRead)
def create_payout(payload: schemas.PayoutCreate, db: Session = Depends(get_db)):
    payout = models.Payout(**payload.model_dump())
    db.add(payout)
    db.commit()
    db.refresh(payout)
    return payout


@router.get("/watchlists", response_model=list[schemas.WatchlistRead])
def list_watchlists(db: Session = Depends(get_db)):
    return db.query(models.Watchlist).order_by(models.Watchlist.created_at.desc()).all()


@router.post("/watchlists", response_model=schemas.WatchlistRead)
def create_watchlist(payload: schemas.WatchlistCreate, db: Session = Depends(get_db)):
    item = models.Watchlist(**payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.get("/jobs", response_model=list[schemas.JobRead])
def list_jobs(db: Session = Depends(get_db)):
    return db.query(models.Job).order_by(models.Job.created_at.desc()).all()
