import logging
from typing import Dict, Any, Optional
from fastapi import APIRouter, Request, HTTPException

logger = logging.getLogger(__name__)
router = APIRouter(tags=["telemetry"])

@router.post("/interaction")
async def log_interaction(request: Request, payload: Dict[str, Any]):
    """
    Log an implicit RLHF preference interaction.
    action_type should be one of: VIEWED, DISMISSED, SAVED, PURCHASED
    """
    try:
        source_id = payload.get("source_garment_id")
        candidate_id = payload.get("recommended_candidate_id")
        action = payload.get("action_type")
        context = payload.get("context_data", {})
        
        # In a real deployed app, auth.uid would come from JWT middleware.
        # But for AI Stylist dev local, we insert an anonymous interaction if user isn't strictly enforced.
        
        if not source_id or not candidate_id or not action:
            raise HTTPException(status_code=400, detail="Missing required telemetry payload")
            
        supabase = request.app.state.supabase
        
        data = {
            "source_garment_id": source_id,
            "recommended_candidate_id": candidate_id,
            "action_type": action,
            "context_data": context
        }
        
        # We use service bypass to avoid RLS anonymous drop for now
        res = supabase.table("user_outfit_interactions").insert(data).execute()
        
        return {"status": "ok", "interaction_id": res.data[0].get("id") if res.data else None}
    except Exception as e:
        logger.error(f"Failed to log interaction: {e}")
        # Telemetry should fail silently
        return {"status": "error", "message": str(e)}
