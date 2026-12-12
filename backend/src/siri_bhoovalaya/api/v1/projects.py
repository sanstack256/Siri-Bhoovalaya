"""Projects REST endpoints."""

import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.models import Artifact, Project
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.schemas.project import ProjectCreate, ProjectListResponse, ProjectResponse

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)) -> ProjectResponse:
    project = Project(
        id=str(uuid.uuid4()),
        owner_id=payload.owner_id,
        name=payload.name.strip(),
        description=payload.description,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return ProjectResponse(
        id=project.id,
        owner_id=project.owner_id,
        name=project.name,
        description=project.description,
        created_at=project.created_at,
        artifact_count=0,
    )


@router.get("", response_model=ProjectListResponse)
def list_projects(db: Session = Depends(get_db)) -> ProjectListResponse:
    projects = db.query(Project).order_by(Project.created_at.desc()).all()
    counts = dict(
        db.query(Artifact.project_id, func.count(Artifact.id))
        .group_by(Artifact.project_id)
        .all()
    )
    items = [
        ProjectResponse(
            id=p.id,
            owner_id=p.owner_id,
            name=p.name,
            description=p.description,
            created_at=p.created_at,
            artifact_count=int(counts.get(p.id, 0)),
        )
        for p in projects
    ]
    return ProjectListResponse(items=items, total=len(items))


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(project_id: str, db: Session = Depends(get_db)) -> ProjectResponse:
    project = db.query(Project).filter(Project.id == project_id).first()
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    count = db.query(func.count(Artifact.id)).filter(Artifact.project_id == project.id).scalar() or 0
    return ProjectResponse(
        id=project.id,
        owner_id=project.owner_id,
        name=project.name,
        description=project.description,
        created_at=project.created_at,
        artifact_count=int(count),
    )
