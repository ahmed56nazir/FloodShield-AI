from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, model_validator

from backend.agents.resource_agent import recommend_resources
from backend.api.incident_models import ProvinceType
from backend.core.security import get_client_ip, require_permission
from backend.database.db import (
    create_resource,
    get_incident_by_id,
    get_resource_by_id,
    list_allocations,
    list_resources,
    record_audit_log,
    record_incident_history,
    review_allocation_atomic,
    save_allocation_recommendations,
    save_incident,
    update_allocation_milestone,
    update_resource,
    utc_now_iso,
)

router = APIRouter(prefix="/api/resources", tags=["Resource Coordination"])

ResourceCategory = Literal[
    "Rescue Boats",
    "Rescue Teams",
    "Ambulances",
    "Medical Teams",
    "Food Supplies",
    "Drinking Water",
    "Temporary Shelters",
    "Emergency Equipment",
]

AvailabilityStatus = Literal["Available", "Limited", "Unavailable", "Maintenance"]
InventorySource = Literal["Simulated", "Verified"]
MilestoneStatus = Literal[
    "Allocation Logged (Simulated)",
    "Preparing (Simulated)",
    "En Route (Simulated)",
    "Delivered / On Site (Simulated)",
    "Cancelled",
]


class ResourceCreate(BaseModel):
    category: ResourceCategory
    name: str = Field(min_length=2, max_length=120)
    province: ProvinceType
    district: str = Field(min_length=2, max_length=100)
    total_quantity: int = Field(ge=0, le=1000000)
    available_quantity: int = Field(ge=0, le=1000000)
    unit: str = Field(default="units", min_length=1, max_length=40)
    availability_status: AvailabilityStatus = "Available"
    inventory_source: InventorySource = "Simulated"
    notes: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_quantities(self):
        if self.available_quantity > self.total_quantity:
            raise ValueError("Available quantity cannot exceed total quantity.")
        return self


class ResourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    total_quantity: int | None = Field(default=None, ge=0, le=1000000)
    available_quantity: int | None = Field(default=None, ge=0, le=1000000)
    unit: str | None = Field(default=None, min_length=1, max_length=40)
    availability_status: AvailabilityStatus | None = None
    inventory_source: InventorySource | None = None
    notes: str | None = Field(default=None, max_length=500)


class AllocationReview(BaseModel):
    decision: Literal["Approve", "Reject"]
    override_quantity: int | None = Field(default=None, ge=0, le=1000000)
    review_notes: str | None = Field(default=None, max_length=500)


class MilestoneUpdate(BaseModel):
    milestone_status: MilestoneStatus
    notes: str | None = Field(default=None, max_length=500)


@router.get("/")
def get_inventory(
    province: str | None = Query(default=None),
    district: str | None = Query(default=None),
    category: str | None = Query(default=None),
    inventory_source: str | None = Query(default=None),
    current_user: dict = Depends(require_permission("view_resources")),
):
    items = list_resources(
        province=province,
        district=district,
        category=category,
        inventory_source=inventory_source,
    )
    return {
        "total_items": len(items),
        "simulated_count": sum(1 for r in items if r["inventory_source"] == "Simulated"),
        "verified_count": sum(1 for r in items if r["inventory_source"] == "Verified"),
        "resources": items,
    }


@router.post("/", status_code=status.HTTP_201_CREATED)
def add_inventory_item(
    payload: ResourceCreate,
    request: Request,
    current_user: dict = Depends(require_permission("manage_resources")),
):
    record = create_resource(payload.model_dump(), actor_username=current_user["username"])
    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="resource_added",
        resource_type="resource",
        resource_id=str(record["resource_id"]),
        ip_address=get_client_ip(request),
        details={"category": record["category"], "district": record["district"], "source": record["inventory_source"]},
    )
    return {"message": "Resource added to inventory.", "resource": record}


@router.patch("/{resource_id}")
def modify_inventory_item(
    resource_id: int,
    payload: ResourceUpdate,
    request: Request,
    current_user: dict = Depends(require_permission("manage_resources")),
):
    existing = get_resource_by_id(resource_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found.")

    new_total = payload.total_quantity if payload.total_quantity is not None else existing["total_quantity"]
    new_avail = payload.available_quantity if payload.available_quantity is not None else existing["available_quantity"]
    if new_avail > new_total:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Available quantity cannot exceed total quantity.",
        )

    updated = update_resource(resource_id, payload.model_dump(exclude_unset=True), actor_username=current_user["username"])
    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="resource_updated",
        resource_type="resource",
        resource_id=str(resource_id),
        ip_address=get_client_ip(request),
        details={"available": updated["available_quantity"], "total": updated["total_quantity"]},
    )
    return {"message": "Resource updated.", "resource": updated}


@router.post("/recommend/{incident_id}")
def generate_incident_recommendations(
    incident_id: str,
    request: Request,
    current_user: dict = Depends(require_permission("recommend_resources")),
):
    incident = get_incident_by_id(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")

    assessment = incident.get("triage")
    if not isinstance(assessment, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please complete AI triage for this incident before requesting resource recommendations.",
        )

    result = recommend_resources(incident, assessment)
    allocations = save_allocation_recommendations(
        incident_id=incident_id,
        recommendations=result["recommendations"],
        requested_by=current_user["username"],
    )

    old_status = incident.get("status", "Received")
    incident["resource_recommendations"] = result
    if old_status in {"Prioritized", "Under Assessment", "Received"} and allocations:
        incident["status"] = "Awaiting Approval"
    incident["updated_at"] = utc_now_iso()
    save_incident(incident)

    record_incident_history(
        incident_id=incident_id,
        action="resources_recommended",
        from_status=old_status,
        to_status=incident["status"],
        actor_username=current_user["username"],
        actor_role=current_user["role"],
        details=f"{len(allocations)} recommendation(s) created; {result['shortage_count']} shortage(s). Awaiting human approval.",
    )
    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="resources_recommended",
        resource_type="incident",
        resource_id=incident_id,
        ip_address=get_client_ip(request),
        details={"count": len(allocations), "shortages": result["shortage_count"]},
    )

    return {
        "message": "Resource recommendations generated. Human approval is required before allocation.",
        "summary": result,
        "allocations": allocations,
    }


@router.get("/allocations")
def get_allocations(
    incident_id: str | None = Query(default=None),
    approval_status: str | None = Query(default=None),
    current_user: dict = Depends(require_permission("view_resources")),
):
    rows = list_allocations(incident_id=incident_id, approval_status=approval_status)
    return {
        "total": len(rows),
        "pending_approval": sum(1 for r in rows if r["approval_status"] == "Pending Approval"),
        "shortage_items": sum(1 for r in rows if int(r["shortage_quantity"]) > 0),
        "allocations": rows,
    }


@router.post("/allocations/{allocation_id}/review")
def review_allocation(
    allocation_id: int,
    payload: AllocationReview,
    request: Request,
    current_user: dict = Depends(require_permission("approve_resources")),
):
    updated, err = review_allocation_atomic(
        allocation_id=allocation_id,
        decision=payload.decision,
        reviewer_username=current_user["username"],
        review_notes=payload.review_notes,
        override_quantity=payload.override_quantity,
    )
    if err:
        code = status.HTTP_404_NOT_FOUND if "not found" in err.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=err)

    inc_id = updated["incident_id"]
    incident = get_incident_by_id(inc_id)
    if incident and payload.decision == "Approve" and incident.get("status") in {"Awaiting Approval", "Prioritized"}:
        old_status = incident["status"]
        incident["status"] = "Response Initiated"
        incident["updated_at"] = utc_now_iso()
        save_incident(incident)
        record_incident_history(
            incident_id=inc_id,
            action="allocation_approved",
            from_status=old_status,
            to_status="Response Initiated",
            actor_username=current_user["username"],
            actor_role=current_user["role"],
            details=f"Approved {updated['allocated_quantity']} x {updated['resource_name']} (simulated allocation).",
        )
    else:
        record_incident_history(
            incident_id=inc_id,
            action=f"allocation_{payload.decision.lower()}d",
            from_status=incident.get("status") if incident else None,
            to_status=incident.get("status") if incident else None,
            actor_username=current_user["username"],
            actor_role=current_user["role"],
            details=f"{payload.decision}d recommendation for {updated['resource_name']}.",
        )

    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action=f"allocation_{payload.decision.lower()}d",
        resource_type="resource_allocation",
        resource_id=str(allocation_id),
        ip_address=get_client_ip(request),
        details={"incident_id": inc_id, "allocated_quantity": updated["allocated_quantity"]},
    )

    return {
        "message": (
            f"Recommendation {payload.decision.lower()}d. "
            "Note: Allocation is simulated and does not represent real-world dispatch."
        ),
        "allocation": updated,
    }


@router.patch("/allocations/{allocation_id}/milestone")
def set_allocation_milestone(
    allocation_id: int,
    payload: MilestoneUpdate,
    request: Request,
    current_user: dict = Depends(require_permission("approve_resources")),
):
    updated, err = update_allocation_milestone(
        allocation_id=allocation_id,
        milestone_status=payload.milestone_status,
        notes=payload.notes,
    )
    if err:
        code = status.HTTP_404_NOT_FOUND if "not found" in err.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=err)

    record_audit_log(
        actor_username=current_user["username"],
        actor_user_id=current_user["user_id"],
        actor_role=current_user["role"],
        action="allocation_milestone_updated",
        resource_type="resource_allocation",
        resource_id=str(allocation_id),
        ip_address=get_client_ip(request),
        details={"milestone_status": payload.milestone_status},
    )
    return {
        "message": f"Simulated milestone updated to '{payload.milestone_status}'.",
        "allocation": updated,
    }
